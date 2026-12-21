#include "treemcp/Version.hpp"

#include "JsonRpc.hpp"
#include "Matches.hpp"
#include "Scheduler.hpp"
#include "SearchCatalog.hpp"
#include "SearchPlan.hpp"
#include "SelfCheck.hpp"
#include "StdioServer.hpp"
#include "Tools.hpp"
#include "WorkerCount.hpp"
#include "Workspace.hpp"

#include <QByteArray>
#include <QCommandLineParser>
#include <QCoreApplication>
#include <QJsonArray>
#include <QSet>
#include <QTextStream>
#include <QTimer>

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstdio>
#include <system_error>
#include <utility>

#ifdef Q_OS_WIN
#include <fcntl.h>
#include <io.h>
#include <QScopeGuard>
#include <qt_windows.h>
#include <shellapi.h>
#else
#include <csignal>
#include <QStringDecoder>
#endif

namespace {

// Qt 6.4 interprets a leading U+FEFF in a separate argument as a byte order
// mark. Preserve literal text just as in --option=VALUE.
QString restoreTextArguments(QStringList& args, const QStringList& options, [[maybe_unused]] char** argv)
{
#ifdef Q_OS_WIN
    const QStringView command(GetCommandLineW());
    if (!command.contains(QChar::ByteOrderMark) && !command.contains(QChar::ByteOrderSwapped)) {
        return {};
    }
    int count = 0;
    auto** wide = CommandLineToArgvW(GetCommandLineW(), &count);
    const auto cleanup = qScopeGuard([wide] { LocalFree(wide); });
    if (wide == nullptr || count != args.size()) {
        return QStringLiteral("Cannot read text arguments from the command line.");
    }
#endif
    for (qsizetype i = 1; i < args.size(); ++i) {
        const bool separate = i > 1 && options.contains(args.at(i - 1));
#ifdef Q_OS_WIN
        if (separate) {
            args[i] = QStringView(wide[i]).toString();
        }
#else
        const auto& arg = args.at(i);
        if (!separate && !(arg.startsWith("--") && arg.contains('=') && options.contains(arg.section('=', 0, 0)))) {
            continue;
        }
        QStringDecoder decoder(
            QStringDecoder::Utf8,
            QStringDecoder::Flag::ConvertInitialBom | QStringDecoder::Flag::Stateless);
        args[i] = decoder.decode(QByteArrayView(argv[i]));
        if (decoder.hasError()) {
            // NUL cannot occur in argv and fails validComponent. Let the parser
            // associate the value with its option, even when a name looks like a flag.
            args[i].append(QChar::Null);
            return QStringLiteral("Expected UTF-8 command-line arguments.");
        }
#endif
    }
    return {};
}

using treemcp::SearchCatalog::Value;

bool searchOptions(const QCommandLineParser& parser, QJsonObject& request, QTextStream& diagnostics)
{
    const bool source = request.value("operation") == "source";
    for (const auto& option : treemcp::SearchCatalog::options()) {
        const auto flag = QString::fromLatin1(option.flag);
        if (!parser.isSet(flag)) {
            continue;
        }
        if (request.isEmpty()) {
            diagnostics << "Use --" << flag << " with search OPERATION.\n";
            return false;
        }
        const auto values = parser.values(flag);
        const auto key = QString::fromLatin1(option.field);
        if (flag == "kind" && source != (key == "kind")) {
            continue;
        }
        if (option.value == Value::Change || (source && option.value == Value::Item)) {
            QJsonArray objects;
            for (const auto& input : values) {
                const auto object = treemcp::JsonRpc::decodeObject(input.toUtf8());
                if (!object) {
                    diagnostics << "Expected a JSON object for --" << flag << ".\n";
                    return false;
                }
                objects.append(*object);
            }
            request.insert(key, objects);
        } else if (option.value == Value::Item) {
            QJsonArray items;
            for (const auto& file : values) {
                items.append(QJsonObject { { "id", QString::number(items.size() + 1) }, { "file", file } });
            }
            request.insert(key, items);
        } else if (option.value == Value::List) {
            request.insert(key, QJsonArray::fromStringList(values));
        } else if (option.value == Value::Flag) {
            request.insert(key, true);
        } else if (values.size() != 1) {
            diagnostics << "Use --" << flag << " once.\n";
            return false;
        } else if (option.value == Value::Number) {
            bool ok = false;
            const int number = values.first().toInt(&ok);
            if (!ok) {
                diagnostics << "Expected an integer for --" << flag << ".\n";
                return false;
            }
            request.insert(key, number);
        } else {
            request.insert(key, values.first());
        }
    }
    return true;
}

int readArguments(const QString& input, QJsonObject& request, QTextStream& diagnostics)
{
    constexpr qsizetype MAX_ARGUMENT_BYTES = 1024 * 1024;
    QByteArray bytes;
    if (input == "-") {
#ifdef Q_OS_WIN
        if (_setmode(_fileno(stdin), _O_BINARY) == -1) {
            diagnostics << "Cannot set stdin to binary mode.\n";
            return 1;
        }
#endif
        bytes.resize(MAX_ARGUMENT_BYTES + 1);
        const auto count = std::fread(bytes.data(), 1, static_cast<size_t>(bytes.size()), stdin);
        if (std::ferror(stdin)) {
            diagnostics << "Cannot read tool arguments from stdin.\n";
            return 1;
        }
        bytes.resize(static_cast<qsizetype>(count));
    } else {
        bytes = input.toUtf8();
    }
    if (bytes.size() > MAX_ARGUMENT_BYTES) {
        diagnostics << "Tool arguments exceed the 1 MiB limit.\n";
        return 2;
    }
    if (bytes.startsWith("\xef\xbb\xbf")) {
        bytes.remove(0, 3);
    }
    const auto args = treemcp::JsonRpc::decodeObject(bytes);
    if (!args) {
        diagnostics << "Expected one UTF-8 JSON object for tool arguments.\n";
        return 2;
    }

    request = *args;
    return 0;
}

int runCall(
    const QString& tool,
    const QJsonObject& args,
    const QString& root,
    QSet<QString> ignoredDirectories,
    qsizetype maxFileBytes,
    int workers,
    int maxBatchQueries,
    QTextStream& diagnostics)
{
    const auto received = std::chrono::steady_clock::now();
    const QJsonValue id(1);
    const auto run = [&](const QString& name, const QJsonObject& validated) -> QJsonObject {
        const std::atomic_bool cancelled { false };
        const auto timeout = std::chrono::milliseconds(validated.value("deadlineMs").toInt());
        const treemcp::SearchStop stop { cancelled, received + timeout };
        if (validated.value("dryRun").toBool()) {
            const auto plan = treemcp::SearchPlan::execute(validated, nullptr, stop);
            return stop.requested() ? treemcp::Tools::planDeadline(id) : treemcp::Tools::dataReply(id, plan);
        }
        treemcp::Workspace workspace { root, std::move(ignoredDirectories) };
        workspace.maxFileBytes = maxFileBytes;
        if (workspace.root->kind() != treemcp::NodeKind::Directory) {
            return treemcp::JsonRpc::error(id, -32602, QStringLiteral("Cannot open workspace root directory."));
        }
        const bool pool =
            name == "batch_search" || (name == "structural_search" && validated.contains("paths") && workers > 1);
        treemcp::Scheduler scheduler(pool ? workers : 0);
        treemcp::FileJobs files;
        auto result = treemcp::Tools::execute(id, name, validated, workspace, stop, scheduler, pool ? &files : nullptr);
        if (name == "symbol_search" && stop.requested()) {
            return treemcp::Tools::planDeadline(id);
        }
        return stop.requested() ? treemcp::Tools::deadlineReply(id, result) : result;
    };
    const auto reply = treemcp::Tools::Catalog(maxBatchQueries, std::nullopt, maxFileBytes)
                           .call(id, { { "name", tool }, { "arguments", args } }, run);
    if (!reply) {
        diagnostics << "Tool did not return a reply.\n";
        return 1;
    }
    if (reply->contains("error")) {
        diagnostics << reply->value("error").toObject().value("message").toString() << '\n';
        return 2;
    }
    const auto result = reply->value("result").toObject();
    const auto text = result.value("content").toArray().first().toObject().value("text").toString();
    if (result.value("isError").toBool()) {
        diagnostics << text << '\n';
        return 1;
    }

    // dataReply already rendered this compact JSON for MCP text clients.
    const auto output = text.toUtf8() + '\n';
#ifdef Q_OS_WIN
    if (_setmode(_fileno(stdout), _O_BINARY) == -1) {
        diagnostics << "Cannot set stdout to binary mode.\n";
        return 1;
    }
#else
    std::signal(SIGPIPE, SIG_IGN);
#endif
    const auto size = static_cast<size_t>(output.size());
    if (std::fwrite(output.constData(), 1, size, stdout) != size || std::fflush(stdout) != 0) {
        diagnostics << "Cannot write tool result to stdout.\n";
        return 1;
    }
    return 0;
}

int selfCheck(QCoreApplication& application)
{
    QTimer::singleShot(0, &application, []() {
        const QStringList failures = treemcp::SelfCheck::run();
        QTextStream report(stderr);
        if (!failures.isEmpty()) {
            report << failures.join(QLatin1Char('\n')) << '\n';
            QCoreApplication::exit(1);
            return;
        }
        report << "Self-check passed: Qt " << qVersion() << ", Tree-sitter and all registered grammars.\n";
        QCoreApplication::exit(0);
    });
    return application.exec();
}

class CommandLine {
public:
    int run(QCoreApplication& application, int argc, char** argv);

private:
    void addSearchOptions();
    bool readInvocation([[maybe_unused]] int argc, [[maybe_unused]] char** argv);
    bool readLimits();
    QSet<QString> ignoredDirectories() const;
    int invokeTool();

    QCommandLineParser arguments;
    QTextStream diagnostics { stderr };
    QStringList textFlags { "--workspace-root" };
    QString mode;
    QString tool;
    QJsonObject request;
    treemcp::WorkspaceMode workspaceMode = treemcp::WorkspaceMode::Project;
    qsizetype maxFileBytes = treemcp::MAX_FILE_BYTES;
    int workers = 0;
    int maxBatchQueries = 0;

    const QStringList defaultIgnored { "docs",         "cmake",      "build", "target",   "venv",
                                       "node_modules", "CMakeFiles", "dist",  "coverage", "__pycache__" };
    const int defaultWorkers = treemcp::WorkerCount::recommended();
    const QCommandLineOption selfCheckOption { QStringLiteral("self-check"),
                                               QStringLiteral(
                                                   "Check the embedded Tree-sitter runtime and grammars, then exit.") };
    const QCommandLineOption workspaceOption { QStringLiteral("workspace-root"),
                                               QStringLiteral(
                                                   "Directory for workspace tools (default: current directory)."),
                                               QStringLiteral("directory"),
                                               QStringLiteral(".") };
    const QCommandLineOption workspaceModeOption {
        QStringLiteral("workspace-mode"),
        QStringLiteral("Interpret --workspace-root as one project or a directory of projects (default: project)."),
        QStringLiteral("project|multi-project"),
        QStringLiteral("project")
    };
    const QCommandLineOption toolArgsOption {
        QStringLiteral("args"),
        QStringLiteral("Tool arguments as a JSON object, or - to read UTF-8 JSON from stdin (default: {})."),
        QStringLiteral("JSON|-"),
        QStringLiteral("{}")
    };
    const QCommandLineOption ignoreDirOption {
        QStringLiteral("ignore-dir"),
        QStringLiteral("Replace the default directory exclusions with these names. Repeatable. Matches exact, "
                       "case-sensitive directory names at any depth in scoped searches and multi-project selection."),
        QStringLiteral("NAME")
    };
    const QCommandLineOption addIgnoreDirOption {
        QStringLiteral("add-ignore-dir"),
        QStringLiteral("Add a directory name after choosing the default, empty, or replacement set. Repeatable."),
        QStringLiteral("NAME")
    };
    const QCommandLineOption removeIgnoreDirOption {
        QStringLiteral("remove-ignore-dir"),
        QStringLiteral("Remove a directory name after all additions, regardless of argument order. Repeatable."),
        QStringLiteral("NAME")
    };
    const QCommandLineOption noDefaultIgnoreOption {
        QStringLiteral("no-default-ignore"),
        QStringLiteral(
            "Start with an empty directory exclusion set unless --ignore-dir is supplied. Default names: %1. "
            "Other workspace filters still apply.")
            .arg(defaultIgnored.join(QStringLiteral(", ")))
    };
    const QCommandLineOption workersOption { QStringList { QStringLiteral("workers"), QStringLiteral("batch-workers") },
                                             QStringLiteral("Number of shared search workers (1 to %1, default %2).")
                                                 .arg(treemcp::WorkerCount::MAX_WORKERS)
                                                 .arg(defaultWorkers),
                                             QStringLiteral("count"),
                                             QString::number(defaultWorkers) };
    const QCommandLineOption fileSizeOption { QStringLiteral("max-file-size"),
                                              QStringLiteral("Workspace source byte limit (%1 to %2, default %1).")
                                                  .arg(treemcp::MAX_FILE_BYTES)
                                                  .arg(treemcp::FILE_SIZE_CEILING),
                                              QStringLiteral("BYTES"),
                                              QString::number(treemcp::MAX_FILE_BYTES) };
    const QCommandLineOption batchQueriesOption { QStringLiteral("max-batch-queries"),
                                                  QStringLiteral("Maximum queries in a batch (1 to %1, default %2).")
                                                      .arg(treemcp::Tools::MAX_BATCH_QUERIES)
                                                      .arg(treemcp::Tools::DEFAULT_BATCH_QUERIES),
                                                  QStringLiteral("count"),
                                                  QString::number(treemcp::Tools::DEFAULT_BATCH_QUERIES) };
};

void CommandLine::addSearchOptions()
{
    arguments.setApplicationDescription(QStringLiteral("Run a TreeMCP stdio server or call one tool and exit."));
    arguments.addPositionalArgument(
        QStringLiteral("call"),
        QStringLiteral("Run a single tool call."),
        QStringLiteral("[call TOOL]"));
    arguments.addPositionalArgument(
        QStringLiteral("search"),
        QStringLiteral(
            "Find definitions, identifier references or syntax nodes, read source, measure or outline code, trace calls, find tests, review impact, map repositories or trace imports."),
        QStringLiteral("[search %1]").arg(treemcp::SearchCatalog::names().join('|')));
    for (const auto& option : treemcp::SearchCatalog::options()) {
        // --kind is singular for source and repeatable for definitions.
        if (textFlags.contains("--" + QString::fromLatin1(option.flag))) {
            continue;
        }
        if (option.value == Value::Text || option.value == Value::List || option.value == Value::Item ||
            option.value == Value::Change)
        {
            textFlags.append("--" + QString::fromLatin1(option.flag));
        }
        arguments.addOption(QCommandLineOption(
            QString::fromLatin1(option.flag),
            QString::fromLatin1(option.description),
            option.value == Value::Flag ? QString() : QString::fromLatin1(option.field)));
    }
}

bool CommandLine::readInvocation([[maybe_unused]] int argc, [[maybe_unused]] char** argv)
{
    const auto positional = arguments.positionalArguments();
    mode = positional.value(0);
    const bool search = mode == "search";
    const bool call = search || mode == "call";
    if (!positional.isEmpty() && !call) {
        diagnostics << "Unexpected positional argument. Use --help.\n";
        return false;
    }
    if (call && (positional.size() != 2 || positional.at(1).isEmpty() || arguments.isSet(selfCheckOption))) {
        diagnostics << "Expected call TOOL or search OPERATION as a separate mode from --self-check. Use --help.\n";
        return false;
    }
    if (call) {
        tool = search ? QStringLiteral("symbol_search") : positional.at(1);
    }
    if (search) {
        request.insert("operation", positional.at(1));
    }
    if (!searchOptions(arguments, request, diagnostics)) {
        return false;
    }
    if (arguments.isSet(toolArgsOption) && (search || !call || arguments.values(toolArgsOption).size() != 1)) {
        diagnostics << "Use --args once with call TOOL.\n";
        return false;
    }
#ifndef Q_OS_WIN
    if (call) {
        // Qt converts Unix arguments to QString, replacing invalid UTF-8.
        for (int i = 1; i < argc; ++i) {
            if (!QByteArrayView(argv[i]).isValidUtf8()) {
                diagnostics << "Expected UTF-8 command-line arguments.\n";
                return false;
            }
        }
    }
#endif
    const QString workspaceModeValue = arguments.value(workspaceModeOption);
    if ((workspaceModeValue != "project" && workspaceModeValue != "multi-project") ||
        arguments.values(workspaceModeOption).size() != 1)
    {
        diagnostics << "Expected --workspace-mode project or multi-project.\n";
        return false;
    }
    workspaceMode =
        workspaceModeValue == "multi-project" ? treemcp::WorkspaceMode::MultiProject : treemcp::WorkspaceMode::Project;
    if (call && workspaceMode == treemcp::WorkspaceMode::MultiProject) {
        diagnostics << "--workspace-mode multi-project is only available over MCP. Use --workspace-root for " << mode
                    << ".\n";
        return false;
    }
    return true;
}

bool CommandLine::readLimits()
{
    const auto sizeText = arguments.value(fileSizeOption);
    bool validSize = false;
    maxFileBytes = sizeText.toLongLong(&validSize);
    if (arguments.values(fileSizeOption).size() != 1 || !validSize ||
        !std::all_of(sizeText.cbegin(), sizeText.cend(), [](QChar c) { return c >= '0' && c <= '9'; }) ||
        maxFileBytes < treemcp::MAX_FILE_BYTES || maxFileBytes > treemcp::FILE_SIZE_CEILING)
    {
        diagnostics << "Expected --max-file-size once, between " << treemcp::MAX_FILE_BYTES << " and "
                    << treemcp::FILE_SIZE_CEILING << " bytes.\n";
        return false;
    }
    bool validWorkers = false;
    workers = arguments.value(workersOption).toInt(&validWorkers);
    if (!validWorkers || workers < 1 || workers > treemcp::WorkerCount::MAX_WORKERS) {
        diagnostics << "Expected --batch-workers or --workers between 1 and " << treemcp::WorkerCount::MAX_WORKERS
                    << ".\n";
        return false;
    }
    bool validBatchQueries = false;
    maxBatchQueries = arguments.value(batchQueriesOption).toInt(&validBatchQueries);
    if (!validBatchQueries || maxBatchQueries < 1 || maxBatchQueries > treemcp::Tools::MAX_BATCH_QUERIES) {
        diagnostics << "Expected --max-batch-queries between 1 and " << treemcp::Tools::MAX_BATCH_QUERIES << ".\n";
        return false;
    }
    return true;
}

QSet<QString> CommandLine::ignoredDirectories() const
{
    QStringList baseNames;
    if (arguments.isSet(ignoreDirOption)) {
        baseNames = arguments.values(ignoreDirOption);
    } else if (!arguments.isSet(noDefaultIgnoreOption)) {
        baseNames = defaultIgnored;
    }
    QSet<QString> names(baseNames.cbegin(), baseNames.cend());
    for (const auto& name : arguments.values(addIgnoreDirOption)) {
        names.insert(name);
    }
    for (const auto& name : arguments.values(removeIgnoreDirOption)) {
        names.remove(name);
    }
    return names;
}

int CommandLine::invokeTool()
{
    try {
        if (mode == "call") {
            if (const int error = readArguments(arguments.value(toolArgsOption), request, diagnostics)) {
                return error;
            }
        }
        return runCall(
            tool,
            request,
            arguments.value(workspaceOption),
            ignoredDirectories(),
            maxFileBytes,
            workers,
            maxBatchQueries,
            diagnostics);
    } catch (const std::exception& error) {
        diagnostics << "Tool execution failed: " << error.what() << '\n';
        return 1;
    } catch (...) {
        diagnostics << "Tool execution failed.\n";
        return 1;
    }
}

int CommandLine::run(QCoreApplication& application, int argc, char** argv)
{
    addSearchOptions();
    const QCommandLineOption helpOption = arguments.addHelpOption();
    const QCommandLineOption versionOption = arguments.addVersionOption();
    arguments.addOption(selfCheckOption);
    arguments.addOption(workspaceOption);
    arguments.addOption(workspaceModeOption);
    arguments.addOption(toolArgsOption);
    const auto directoryOptions = { &ignoreDirOption, &addIgnoreDirOption, &removeIgnoreDirOption };
    for (const auto* option : directoryOptions) {
        arguments.addOption(*option);
        textFlags.append("--" + option->names().constFirst());
    }
    arguments.addOption(noDefaultIgnoreOption);
    arguments.addOption(workersOption);
    arguments.addOption(fileSizeOption);
    arguments.addOption(batchQueriesOption);

    auto commandLine = application.arguments();
    const auto textError = restoreTextArguments(commandLine, textFlags, argv);
    if (!arguments.parse(commandLine)) {
        diagnostics << arguments.errorText() << '\n';
        return 2;
    }
    if (arguments.isSet(helpOption)) {
        diagnostics << arguments.helpText();
        return 0;
    }
    if (arguments.isSet(versionOption)) {
        diagnostics << "treemcp " << treemcp::VERSION << '\n';
        return 0;
    }
    for (const auto* option : directoryOptions) {
        const auto names = arguments.values(*option);
        if (!std::all_of(names.cbegin(), names.cend(), treemcp::validComponent)) {
            diagnostics << "Expected a single directory name for --" << option->names().constFirst() << ".\n";
            return 2;
        }
    }
    if (!textError.isEmpty()) {
        diagnostics << textError << '\n';
        return 2;
    }
    if (!readInvocation(argc, argv) || !readLimits()) {
        return 2;
    }
    if (arguments.isSet(selfCheckOption)) {
        return selfCheck(application);
    }
    if (!tool.isEmpty()) {
        return invokeTool();
    }
    treemcp::Workspace workspace { arguments.value(workspaceOption), ignoredDirectories() };
    workspace.maxFileBytes = maxFileBytes;
    if (workspace.root->kind() != treemcp::NodeKind::Directory) {
        diagnostics << "Cannot open workspace root directory.\n";
        return 2;
    }
    return treemcp::StdioServer::run(application, workspace, workers, maxBatchQueries, {}, workspaceMode);
}

} // namespace

int main(int argc, char* argv[])
{
    // Qt caches this setting on the first regex compilation. Keep glob matching
    // in the interpreter even if the parent process explicitly enabled the JIT.
    if (!qputenv("QT_ENABLE_REGEXP_JIT", QByteArrayLiteral("0"))) {
        std::fputs("Cannot disable the Qt regular expression JIT.\n", stderr);
        return 1;
    }
    treemcp::installParseBudget();
    QCoreApplication application(argc, argv);
    QCoreApplication::setApplicationName(QStringLiteral("treemcp"));
    QCoreApplication::setApplicationVersion(QString::fromLatin1(treemcp::VERSION));

    return CommandLine().run(application, argc, argv);
}
