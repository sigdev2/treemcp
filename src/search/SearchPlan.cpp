#include "SearchPlan.hpp"

#include "CallGraph.hpp"
#include "DeclarationSelector.hpp"
#include "DeclarationSource.hpp"
#include "Definitions.hpp"
#include "FileGroup.hpp"
#include "FileMetrics.hpp"
#include "FileSkeleton.hpp"
#include "LanguageRegistry.hpp"
#include "Matches.hpp"
#include "NodeAt.hpp"
#include "References.hpp"
#include "Repository.hpp"
#include "SearchCatalog.hpp"
#include "SearchResult.hpp"
#include "SingleFile.hpp"
#include "Workspace.hpp"
#include "WorkspaceFilter.hpp"

#include <QJsonArray>
#include <QJsonDocument>
#include <QSet>

#include <utility>

namespace treemcp::SearchPlan {
namespace {

QStringList strings(const QJsonValue& value)
{
    QStringList result;
    for (const auto entry : value.toArray()) {
        result.append(entry.toString());
    }
    return result;
}

FileScope searchScope(const QJsonObject& plan, const LanguageDefinition* grammar)
{
    QStringList extensions;
    if (grammar) {
        extensions = grammar->extensions;
    } else {
        for (const auto& entry : LanguageRegistry::getLanguages()) {
            extensions.append(entry.extensions);
        }
        extensions.removeDuplicates();
    }
    return { strings(plan.value("scope")), strings(plan.value("include")), strings(plan.value("exclude")), extensions };
}

// Keep the selected file prefix independent of worker completion order.
template<class Collector>
QJsonObject scan(
    const QJsonObject& plan,
    const Workspace& workspace,
    const LanguageDefinition* grammar,
    const PreparedGlobs& globs,
    const SearchStop& stop,
    Collector& search)
{
    int filesRead = 0;
    QJsonArray scanned, diagnostics, limits;
    bool partial = false;
    bool clipped = false;
    bool filesClipped = false;
    bool syntaxErrors = false;
    int parsed = 0;
    qsizetype fileBytes = 32 * 1024;
    qsizetype diagnosticBytes = 16 * 1024;
    const auto diagnose = [&](const QString& path, const QString& message) {
        if (diagnostics.size() >= 16 ||
            !SingleFile::appendEntry(diagnostics, { { "path", path }, { "message", message } }, diagnosticBytes))
        {
            clipped = true;
        }
    };
    const auto report = [&](const QString& path, const QString& message, ScanFailure failure) {
        partial = true;
        if (failure == ScanFailure::FileLimit) {
            limits.append("maxFiles");
        }
        diagnose(path, message);
    };
    const auto collect = [&](const QString& path, const SourceRead& read) {
        if (const auto* error = std::get_if<QString>(&read)) {
            report(path, *error, ScanFailure::File);
            return;
        }
        const auto* source = std::get_if<QByteArray>(&read);
        if (!source) {
            if (plan.value("strategy") == "module_graph") {
                report(path, "Skipped non-UTF-8 or binary source", ScanFailure::File);
            }
            // Scoped searches skip binary entries. readWorkspaceFile rejects them for explicit files.
            return;
        }
        ++filesRead;
        const auto* selected = grammar ? grammar : moduleGrammar(path);
        if (!selected) {
            report(path, "No grammar for module", ScanFailure::File);
            return;
        }
        const auto [tree, parseError] = parseTree(*source, selected->language, stop);
        if (!tree) {
            report(path, parseError, ScanFailure::File);
            return;
        }
        ++parsed;
        fileBytes -= QJsonDocument(QJsonArray { path }).toJson(QJsonDocument::Compact).size();
        if (fileBytes >= 0) {
            scanned.append(path);
        } else {
            filesClipped = true;
        }
        const auto root = ts_tree_root_node(tree.get());
        if (ts_node_has_error(root)) {
            syntaxErrors = true;
            report(path, "Syntax errors in source", ScanFailure::File);
        }
        const auto issue = search.collect(root, *source, path);
        if (!issue.isEmpty()) {
            if (!limits.contains("analysis")) {
                limits.append("analysis");
            }
            // Definitions mark only the groups that depend on the extractor.
            partial |= plan.value("operation") != "definitions";
            diagnose(path, issue);
        }
    };
    const auto rootPath = plan.value("file").toString();
    if (!rootPath.isEmpty()) {
        const auto read = readWorkspaceFile(workspace, rootPath, [&] { return stop.requested(); });
        if (const auto* error = std::get_if<QString>(&read)) {
            return failure("failed", *error);
        }
        collect(rootPath, read);
    }
    // A failed root parse must never promote the first scoped file to the root.
    if (plan.contains("scope") && (rootPath.isEmpty() || parsed == 1) && !search.finished()) {
        const int maximum = plan.value("maxFiles").toInt();
        int selected = rootPath.isEmpty() ? 0 : 1;
        const auto scope = searchScope(plan, grammar);
        const auto error = scanWorkspace(
            workspace,
            scope,
            [&](const QString& path, SelectedFile file) {
                if (path == rootPath) {
                    return true;
                }
                if (selected == maximum) {
                    report(path, "Workspace file limit exceeded", ScanFailure::FileLimit);
                    return false;
                }
                ++selected;
                collect(path, std::move(file).read([&] { return stop.requested(); }));
                return !stop.requested() && !search.finished();
            },
            report,
            { maximum, [&] { return stop.requested(); }, &globs, true });
        if (!error.isEmpty()) {
            return failure("failed", error);
        }
    }
    if (filesClipped || clipped) {
        limits.append("metadata");
    }
    QJsonObject data { { "scope",
                         QJsonObject { { "files", scanned },
                                       { "filesTruncated", filesClipped },
                                       { "filesRead", filesRead },
                                       { "treeBuilds", parsed } } },
                       { "diagnostics", diagnostics },
                       { "limitsReached", limits },
                       { "incomplete", partial },
                       { "hasSyntaxErrors", syntaxErrors },
                       { "truncated", clipped || filesClipped },
                       { "empty", parsed == 0 } };
    return data;
}

QJsonObject definitions(
    const QJsonObject& plan,
    const Workspace& workspace,
    const LanguageDefinition& grammar,
    const PreparedGlobs& globs,
    const SearchStop& stop)
{
    Definitions::Search search(plan, grammar.language, stop);
    auto data = scan(plan, workspace, &grammar, globs, stop, search);
    if (data.contains("status")) {
        return data;
    }
    auto limits = data.value("limitsReached").toArray();
    const bool partial = data.value("incomplete").toBool();
    bool clipped = data.value("truncated").toBool();
    QJsonArray items;
    bool empty = true;
    bool incomplete = partial;
    for (const auto key : search.limits()) {
        limits.append(key);
    }
    for (const auto& item : search.results()) {
        auto status = SearchResult::statusFor(partial || item.partial, item.clipped, item.names.isEmpty());
        QJsonObject entry { { "kind", item.kind }, { "matches", item.names } };
        if (!item.error.isEmpty()) {
            status = "failed";
            entry.insert("error", item.error);
        }
        entry.insert("status", status);
        entry.insert("absenceSupported", status == "empty");
        items.append(entry);
        incomplete |= item.partial || !item.error.isEmpty();
        clipped |= item.clipped;
        empty &= item.names.isEmpty();
    }
    data.insert("items", items);
    data.insert("limitsReached", limits);
    data.insert("incomplete", incomplete);
    data.insert("truncated", clipped);
    data.insert("empty", empty);
    return data;
}

// The same file selection rules apply to single requests and each grouped item.
QJsonObject selectLanguage(QJsonObject& args, const SearchCatalog::Spec& spec)
{
    auto language = args.value("language").toString();
    if (args.contains("file")) {
        const auto path = args.value("file").toString();
        if (path == "." || !validSelector(path)) {
            return failure("invalid", "Expected a project-relative file");
        }
        const auto suffix = path.mid(path.lastIndexOf('.'));
        QStringList choices;
        for (const auto& candidate : LanguageRegistry::getLanguages()) {
            if (candidate.extensions.contains(suffix)) {
                choices.append(candidate.id);
            }
        }
        if (suffix == ".h" && args.value("target").toString().contains("::")) {
            choices.removeAll("c");
        }
        if (language.isEmpty() && choices.size() == 1) {
            language = choices.first();
            args.insert("language", language);
        } else if (!language.isEmpty() && !choices.isEmpty() && !choices.contains(language)) {
            return failure("invalid", "Language conflicts with file extension. Expected " + choices.join(" or "));
        }
    }
    if (language.isEmpty()) {
        return failure("invalid", "Specify language for a search scope or an ambiguous or unknown file extension");
    }
    const auto* grammar = LanguageRegistry::getLanguage(language);
    if (!grammar || !grammar->operations.testFlag(spec.operation)) {
        return failure("unsupported", "Unsupported operation for " + language);
    }
    return {};
}

QJsonObject selectChanges(QJsonObject& args, const SearchCatalog::Spec& spec)
{
    if (!args.value("impact").toBool() || !args.contains("scope") || args.contains("file") || args.contains("target") ||
        args.contains("signature") || args.contains("startByte"))
    {
        return failure("invalid", "changes requires impact and scope instead of a single call root");
    }
    QJsonArray changes;
    for (const auto value : args.value("changes").toArray()) {
        auto change = value.toObject();
        const bool target = change.contains("target");
        const bool range = change.contains("endByte");
        if ((range &&
             (target || !change.contains("startByte") ||
              change.value("startByte").toInt() >= change.value("endByte").toInt())) ||
            (!target && (change.contains("signature") || !change.contains("startByte"))))
        {
            return failure("invalid", "Expected a declaration selector or a nonempty startByte/endByte range");
        }
        if (const auto error = DeclarationSelector::normalize(change); !error.isEmpty()) {
            return failure("invalid", error);
        }
        auto selection = change;
        if (args.contains("language")) {
            selection.insert("language", args.value("language"));
        }
        if (const auto error = selectLanguage(selection, spec); !error.isEmpty()) {
            return error;
        }
        args.insert("language", selection.value("language"));
        changes.append(change);
    }
    args.insert("changes", changes);
    return {};
}

bool hasSelector(const QJsonObject& args)
{
    return args.contains("target") || args.contains("kind") || args.contains("signature") || args.contains("startByte");
}

QJsonObject selectItem(QJsonObject& item, const SearchCatalog::Spec& spec)
{
    const bool source = spec.operation == SearchCatalog::Operation::Source;
    if (source) {
        if (!item.contains("target")) {
            return failure("invalid", "Source requires a target");
        }
        if (const auto error = DeclarationSelector::normalize(item); !error.isEmpty()) {
            return failure("invalid", error);
        }
    } else if (hasSelector(item)) {
        return failure("invalid", "Outline does not take declaration selectors");
    }
    if (const auto error = selectLanguage(item, spec); !error.isEmpty()) {
        return error;
    }
    const auto language = item.value("language").toString();
    if (item.contains("kind") &&
        !LanguageRegistry::getLanguage(language)->definitionKinds.contains(item.value("kind").toString()))
    {
        return failure(
            "unsupported",
            "Unsupported declaration kind for " + language + ". Check languages for definitionKinds.");
    }
    return {};
}

QJsonObject selectInputs(QJsonObject& args, const SearchCatalog::Spec& spec)
{
    using SearchCatalog::Input;
    const bool file = args.contains("file");
    const bool scope = args.contains("scope");
    switch (spec.input) {
    case Input::Repository: {
        const bool graph = spec.operation == SearchCatalog::Operation::Dependencies;
        if (!scope || file != graph) {
            return failure("invalid", "Expected scope for repository_map or file and scope for dependencies");
        }
        const auto* grammar = LanguageRegistry::getLanguage(args.value("language").toString());
        if (args.contains("language") && (!grammar || !grammar->operations.testFlag(spec.operation))) {
            return failure("unsupported", "Unsupported repository grammar");
        }
        for (const auto key : { "file", "destination" }) {
            if (args.contains(key)) {
                const auto path = args.value(key).toString();
                const auto* selected = moduleGrammar(path, grammar);
                if (!validSelector(path) || !selected || !selected->operations.testFlag(spec.operation)) {
                    return failure("invalid", "Expected a project-relative module with a supported extension");
                }
            }
        }
        break;
    }
    case Input::CallRoot:
        if (args.contains("changes")) {
            if (const auto error = selectChanges(args, spec); !error.isEmpty()) {
                return error;
            }
            break;
        }
        if (!file || !scope || !args.contains("target")) {
            return failure("invalid", "Calls require file, scope and target");
        }
        if (const auto error = DeclarationSelector::normalize(args); !error.isEmpty()) {
            return failure("invalid", error);
        }
        break;
    case Input::FileOrScope:
        if (file == scope) {
            return failure("invalid", "Specify either file or scope");
        }
        break;
    case Input::File:
        if (!file) {
            return failure("invalid", "Missing argument: file");
        }
        break;
    case Input::FileOrItems:
        if (args.contains("items")) {
            if (file || args.contains("language") || hasSelector(args)) {
                return failure("invalid", "Set file, language and selectors on individual items only");
            }
            QSet<QString> ids;
            QJsonArray items;
            for (const auto value : args.value("items").toArray()) {
                auto item = value.toObject();
                const auto id = item.value("id").toString();
                if (id.trimmed().isEmpty() || ids.contains(id)) {
                    return failure("invalid", "Expected unique nonblank item IDs");
                }
                ids.insert(id);
                auto error = selectItem(item, spec);
                if (!error.isEmpty()) {
                    error.insert("message", id + ": " + error.value("message").toString());
                    return error;
                }
                items.append(item);
            }
            args.insert("items", items);
            return {};
        }
        if (!file) {
            return failure("invalid", "Specify file or items");
        }
        return selectItem(args, spec);
    }
    for (const auto& path : strings(args.value("scope"))) {
        if (!validSelector(path)) {
            return failure("invalid", "Expected a relative workspace path");
        }
    }
    return spec.input == Input::Repository ? QJsonObject {} : selectLanguage(args, spec);
}

} // namespace

QJsonObject failure(const QString& status, const QString& message)
{
    auto data = SearchResult::result(status, status == "failed" ? "inspectError" : "reviseRequest");
    data.insert("message", message);
    return data;
}

QJsonObject prepare(QJsonObject& args, int batchLimit)
{
    using Op = SearchCatalog::Operation;
    const auto* spec = SearchCatalog::find(args.value("operation").toString());
    if (!spec) {
        return failure("unsupported", "Unsupported symbol_search operation");
    }
    const auto op = spec->operation;
    const bool scope = args.contains("scope");
    if (args.value("missingDocs").toBool()) {
        if (!args.value("documentation").toBool(true) || args.contains("maxDocBytes")) {
            return failure("invalid", "missingDocs requires documentation and omits summaries");
        }
        args.insert("documentation", true);
    } else if (args.value("documentation").toBool()) {
        if (!args.contains("maxDocBytes")) {
            args.insert("maxDocBytes", 256);
        }
    } else if (args.contains("maxDocBytes")) {
        return failure("invalid", "maxDocBytes requires documentation");
    }
    if (args.value("breakdown").toBool() || args.contains("minLines") || args.contains("minComplexity") ||
        args.contains("minNesting"))
    {
        if (!args.value("details").toBool(true)) {
            return failure("invalid", "Metric thresholds and breakdown require function details");
        }
        args.insert("details", true);
    }
    const bool details = args.value("details").toBool();
    if (op == Op::Dependencies && !args.contains("direction")) {
        args.insert("direction", "forward");
    }
    if (op == Op::RepositoryMap && !args.contains("maxEntries")) {
        args.insert("maxEntries", 10);
    }
    if (op == Op::Tests && !args.contains("depth")) {
        args.insert("depth", 3);
    }
    if (op == Op::Source && !args.contains("maxTextBytes")) {
        args.insert("maxTextBytes", 4096);
    }
    const auto invalid = [](const QString& message) { return failure("invalid", message); };
    for (const auto& field : SearchCatalog::options()) {
        const auto key = QString::fromLatin1(field.field);
        const bool scoped = field.requirement == SearchCatalog::Requirement::Scope;
        const bool detail = field.requirement == SearchCatalog::Requirement::DetailOrOutline && op != Op::Outline &&
            op != Op::RepositoryMap;
        if (!field.operations.testFlag(op) || (scoped && !scope) || (detail && !details)) {
            if (args.contains(key)) {
                return invalid(key + " does not apply to this operation, scope or detail level");
            }
        } else if (field.defaultValue >= 0 && !args.contains(key)) {
            args.insert(key, field.defaultValue);
        }
    }
    if (const auto error = selectInputs(args, *spec); !error.isEmpty()) {
        return error;
    }
    args.insert("strategy", QString::fromLatin1(spec->strategy));
    args.insert("fields", QString::fromLatin1(spec->fields));
    if (args.value("impact").toBool()) {
        args.insert("fields", "impact");
    }
    if (op == Op::NodeAt) {
        if (args.value("maxTextBytes").toInt() > 4096) {
            return invalid("node_at accepts at most 4096 text bytes");
        }
        if (args.contains("row") != args.contains("column") || args.contains("row") == args.contains("startByte")) {
            return invalid("node_at requires either startByte or both row and column");
        }
    } else if (op == Op::Source) {
        if (args.value("maxTextBytes").toInt() == 0) {
            return invalid("Source requires a positive maxTextBytes");
        }
    } else if (op == Op::Metrics) {
        if (args.value("totalsOnly").toBool()) {
            if (details) {
                return invalid("totalsOnly and details cannot both be true");
            }
            args.insert("fields", "totals");
        } else if (details) {
            args.insert("fields", "functions");
        }
    } else if (op == Op::References) {
        if (args.value("name").toString().trimmed().isEmpty()) {
            return invalid("References require an identifier name");
        }
    } else if (op == Op::Definitions) {
        if ((args.contains("name") && args.contains("prefix")) ||
            (args.contains("qualifiedName") &&
             (args.contains("owner") || args.contains("name") || args.contains("prefix"))))
        {
            return invalid("Use qualifiedName alone, or combine owner with at most one of name and prefix");
        }
        const auto language = args.value("language").toString();
        const auto available = QJsonArray::fromStringList(LanguageRegistry::getLanguage(language)->definitionKinds);
        QJsonArray kinds;
        const auto selected = args.value("kinds").toArray();
        for (const auto kind : available) {
            if (selected.isEmpty() ? (kind == "class" || kind == "function") : selected.contains(kind)) {
                kinds.append(kind);
            }
        }
        for (const auto kind : selected) {
            if (!available.contains(kind)) {
                return failure(
                    "unsupported",
                    QStringLiteral("%1 has no %2 template. Check languages for definitionKinds.")
                        .arg(language, kind.toString()));
            }
        }
        if (!selected.isEmpty() && selected.size() != kinds.size()) {
            return invalid("Duplicate definition kind");
        }
        if (kinds.size() > batchLimit) {
            return invalid("Selected kinds exceed max-batch-queries. Specify fewer kinds explicitly");
        }
        const bool qualified = args.contains("owner") || args.contains("qualifiedName");
        const bool bindings =
            kinds.contains("variable") || kinds.contains("import") || (language == "python" && kinds.contains("type"));
        if (bindings && (qualified || args.value("missingDocs").toBool())) {
            return failure(
                "unsupported",
                "Owner, qualifiedName and missingDocs require declaration kinds other than variable, import or Python type aliases");
        }
        args.insert("kinds", kinds);
        if (kinds.size() > 1) {
            args.insert("strategy", "batch_search");
        }
        args.insert("templateVersion", Definitions::VERSION);
        if (details) {
            args.insert("fields", "signatures");
        }
    }
    auto plan = args;
    const bool dry = plan.take("dryRun").toBool();
    plan.remove("projectRoot");
    if (QJsonDocument(plan).toJson(QJsonDocument::Compact).size() > 16 * 1024) {
        return invalid("Normalized plan exceeds 16 KiB");
    }
    if (dry && args.contains("projectRoot") && !validProjectRoot(args.value("projectRoot").toString())) {
        return invalid("Expected an unambiguous absolute projectRoot without '..'");
    }
    return {};
}

QJsonObject execute(const QJsonObject& arguments, const Workspace* workspace, const SearchStop& stop)
{
    auto plan = arguments;
    plan.remove("projectRoot");
    using Op = SearchCatalog::Operation;
    const auto* spec = SearchCatalog::find(plan.value("operation").toString());
    if (!spec) {
        return failure("unsupported", "Unsupported search operation");
    }
    const bool graph = spec->input == SearchCatalog::Input::CallRoot;
    const bool lookup = spec->operation == Op::NodeAt;
    const bool outline = spec->operation == Op::Outline;
    const bool metrics = spec->operation == Op::Metrics;
    QJsonObject data;
    // Both modes compile filters on a worker. A preview never opens a project.
    PreparedGlobs globs;
    const auto globError =
        globs.prepare(strings(plan.value("include")), strings(plan.value("exclude")), [&] { return stop.requested(); });
    if (!globError.isEmpty()) {
        return failure("invalid", globError);
    }
    if (plan.take("dryRun").toBool()) {
        auto reply = SearchResult::result("planned", "execute");
        reply.insert("plan", plan);
        return reply;
    }
    if (!workspace) {
        return failure("failed", "Missing workspace");
    }
    const bool grouped = plan.contains("items");
    const auto* grammar = LanguageRegistry::getLanguage(plan.value("language").toString());
    if (grouped) {
        data = FileGroup::execute(plan, *workspace, stop);
    } else if (spec->input == SearchCatalog::Input::Repository) {
        Repository search(plan, stop);
        data = scan(plan, *workspace, grammar, globs, stop, search);
        if (!data.contains("status")) {
            search.finish(data);
        }
    } else if (graph) {
        const auto scope = searchScope(plan, grammar);
        auto raw = callGraph(plan, *workspace, scope, globs, *grammar, stop);
        if (const auto* error = std::get_if<QString>(&raw)) {
            data = failure("failed", *error);
        } else {
            data = std::get<QJsonObject>(std::move(raw));
        }
    } else if (outline || lookup || spec->operation == Op::Source) {
        const auto source =
            readWorkspaceFile(*workspace, plan.value("file").toString(), [&] { return stop.requested(); });
        if (const auto* bytes = std::get_if<QByteArray>(&source)) {
            if (lookup) {
                data = nodeAt(*bytes, grammar->language, plan, stop);
            } else {
                const auto [tree, parseError] = parseTree(*bytes, grammar->language, stop);
                if (!tree) {
                    data = failure("failed", parseError);
                } else if (outline) {
                    data = fileSkeleton(ts_tree_root_node(tree.get()), *bytes, plan, stop);
                } else {
                    data = declarationSources(
                               ts_tree_root_node(tree.get()),
                               *bytes,
                               { plan },
                               plan.value("maxTextBytes").toInt(),
                               stop)
                               .first();
                }
            }
        } else {
            const auto* error = std::get_if<QString>(&source);
            data = failure("failed", error ? *error : QStringLiteral("Expected UTF-8 source"));
        }
    } else if (spec->operation == Op::References) {
        References search(plan, stop);
        data = scan(plan, *workspace, grammar, globs, stop, search);
        if (!data.contains("status")) {
            search.finish(data);
        }
    } else if (metrics) {
        FileMetrics search(plan, stop);
        data = scan(plan, *workspace, grammar, globs, stop, search);
        if (!data.contains("status")) {
            search.finish(data);
        }
    } else if (spec->operation == Op::Definitions) {
        data = definitions(plan, *workspace, *grammar, globs, stop);
    } else {
        return failure("unsupported", "Unsupported search strategy");
    }
    return SearchResult::finish(plan, std::move(data), spec->operation);
}

} // namespace treemcp::SearchPlan
