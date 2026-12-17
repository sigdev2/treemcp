#include "SearchPlan.hpp"

#include "CallGraph.hpp"
#include "FileSkeleton.hpp"
#include "LanguageRegistry.hpp"
#include "Matches.hpp"
#include "SingleFile.hpp"
#include "Workspace.hpp"
#include "WorkspaceFilter.hpp"

#include <QJsonArray>
#include <QJsonDocument>

#include <vector>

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

QJsonObject result(const QString& status, const QString& next)
{
    return { { "status", status }, { "next", next }, { "absenceSupported", status == "empty" } };
}

QString statusFor(bool partial, bool clipped, bool empty)
{
    if (partial) {
        return "partial";
    }
    if (clipped) {
        return "clipped";
    }
    return empty ? "empty" : "complete";
}

struct Template {
    QString kind;
    CompiledQuery query;
    QJsonArray names;
    QString error;
    bool partial = false;
    bool clipped = false;
};

FileScope searchScope(const QJsonObject& plan, const LanguageDefinition& grammar)
{
    return { strings(plan.value("scope")),
             strings(plan.value("include")),
             strings(plan.value("exclude")),
             grammar.extensions };
}

// Compile once per kind. An ordered walk keeps both the selected file prefix
// and the per-kind limits independent of worker completion order.
QJsonObject definitions(
    const QJsonObject& plan,
    const Workspace& workspace,
    const LanguageDefinition& grammar,
    const SearchStop& stop)
{
    const auto kinds = plan.value("kinds").toArray();
    std::vector<Template> queries(static_cast<size_t>(kinds.size()));
    for (qsizetype i = 0; i < kinds.size(); ++i) {
        auto& item = queries[static_cast<size_t>(i)];
        item.kind = kinds.at(i).toString();
        const auto pattern = item.kind == "function" ? "(function_definition name: (identifier) @name)"
                                                     : "(class_definition name: (identifier) @name)";
        const auto compiled = item.query.compile(grammar.language, pattern, stop);
        if (const auto* error = std::get_if<QueryDiagnostic>(&compiled)) {
            item.error = error->message;
        }
    }

    QJsonArray scanned, diagnostics, limits;
    bool partial = false;
    bool clipped = false;
    bool filesClipped = false;
    bool syntaxErrors = false;
    int parsed = 0;
    qsizetype fileBytes = 32 * 1024;
    qsizetype diagnosticBytes = 16 * 1024;
    qsizetype remaining = 160 * 1024;
    const int maxMatches = plan.value("maxMatches").toInt();
    const auto report = [&](const QString& path, const QString& message, ScanFailure failure) {
        partial = true;
        if (failure == ScanFailure::FileLimit) {
            limits.append("maxFiles");
        }
        if (diagnostics.size() >= 16 ||
            !SingleFile::appendEntry(diagnostics, { { "path", path }, { "message", message } }, diagnosticBytes))
        {
            clipped = true;
        }
    };
    const auto collect = [&](const QString& path, const SourceRead& read) {
        if (const auto* error = std::get_if<QString>(&read)) {
            report(path, *error, ScanFailure::File);
            return;
        }
        const auto* source = std::get_if<QByteArray>(&read);
        if (!source) {
            report(path, "Expected UTF-8 source", ScanFailure::File);
            return;
        }
        const auto tree = parseTree(*source, grammar.language, stop);
        if (!tree) {
            report(path, "Cannot parse source", ScanFailure::File);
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
        for (auto& item : queries) {
            if (!item.error.isEmpty() || item.clipped || stop.requested()) {
                continue;
            }
            item.error = visitMatches(
                root,
                *source,
                item.query,
                [&](const TSQueryMatch& match, bool) {
                    if (item.names.size() == maxMatches) {
                        item.clipped = true;
                        if (!limits.contains("maxMatches")) {
                            limits.append("maxMatches");
                        }
                        return false;
                    }
                    const auto hit = copyMatch(match, item.query.query.get(), *source, path, {});
                    const auto& capture = hit.captures.front();
                    const bool shortened = hit.clipped();
                    QJsonObject name { { "name", QString::fromUtf8(capture.text) },
                                       { "path", path },
                                       { "range", nodeRange(match.captures[0].node) } };
                    if (shortened) {
                        name.insert("nameTruncated", true);
                    }
                    item.clipped = !SingleFile::appendEntry(item.names, name, remaining) || shortened;
                    if (item.clipped && !limits.contains("outputBytes")) {
                        limits.append("outputBytes");
                    }
                    return !item.clipped;
                },
                item.partial,
                stop);
        }
    };
    if (plan.contains("file")) {
        const auto path = plan.value("file").toString();
        const auto read = readWorkspaceFile(workspace, path, [&] { return stop.requested(); });
        if (const auto* error = std::get_if<QString>(&read)) {
            return failure("failed", *error);
        }
        collect(path, read);
    } else {
        const auto scope = searchScope(plan, grammar);
        const auto error = scanWorkspace(
            workspace,
            scope,
            [&](const QString& path, SelectedFile file) {
                collect(path, std::move(file).read([&] { return stop.requested(); }));
                return !stop.requested();
            },
            report,
            { plan.value("maxFiles").toInt(), [&] { return stop.requested(); }, nullptr, true });
        if (!error.isEmpty()) {
            return failure("failed", error);
        }
    }
    if (filesClipped || clipped) {
        limits.append("metadata");
    }
    QJsonArray items;
    bool empty = true;
    bool incomplete = partial;
    clipped |= filesClipped;
    for (const auto& item : queries) {
        auto status = statusFor(partial || item.partial, item.clipped, item.names.isEmpty());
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
    return { { "scope",
               QJsonObject { { "files", scanned }, { "filesTruncated", filesClipped }, { "treeBuilds", parsed } } },
             { "items", items },
             { "diagnostics", diagnostics },
             { "limitsReached", limits },
             { "incomplete", incomplete },
             { "hasSyntaxErrors", syntaxErrors },
             { "truncated", clipped },
             { "empty", empty } };
}

} // namespace

QJsonObject failure(const QString& status, const QString& message)
{
    auto data = result(status, status == "failed" ? "inspectError" : "reviseRequest");
    data.insert("message", message);
    return data;
}

QJsonObject prepare(QJsonObject& args, int batchLimit)
{
    const auto op = args.value("operation").toString();
    auto language = args.value("language").toString();
    const bool outline = op == "outline";
    const bool graph = op == "callers" || op == "callees";
    const bool names = op == "definitions";
    const bool file = args.contains("file");
    const bool scope = args.contains("scope");
    const auto invalid = [](const QString& message) { return failure("invalid", message); };
    if ((graph && (!file || !scope || !args.contains("target"))) || (outline && (!file || scope)) ||
        (names && file == scope))
    {
        return invalid(
            "Calls require file, scope and target. Outline requires file only. Definitions take either file or scope.");
    }
    if (file && (args.value("file") == "." || !validSelector(args.value("file").toString()))) {
        return invalid("Expected a project-relative file");
    }
    for (const auto& path : strings(args.value("scope"))) {
        if (!validSelector(path)) {
            return invalid("Expected a relative workspace path");
        }
    }
    if (file) {
        const auto path = args.value("file").toString();
        const auto suffix = path.mid(path.lastIndexOf('.'));
        QStringList choices;
        for (const auto& candidate : LanguageRegistry::getLanguages()) {
            if (candidate.extensions.contains(suffix)) {
                choices.append(candidate.id);
            }
        }
        // Of the two grammars registered for .h, only C++ has qualified names.
        if (graph && suffix == ".h" && args.value("target").toString().contains("::")) {
            choices.removeAll("c");
        }
        if (language.isEmpty() && choices.size() == 1) {
            language = choices.first();
            args.insert("language", language);
        } else if (!language.isEmpty() && !choices.isEmpty() && !choices.contains(language)) {
            return invalid("Language conflicts with file extension. Expected " + choices.join(" or "));
        }
    }
    if (language.isEmpty()) {
        return invalid("Specify language for a search scope or an ambiguous or unknown file extension");
    }
    if (names && language != "python") {
        return failure("unsupported", "Definition templates require Python");
    }
    if (!names && args.contains("kinds")) {
        return invalid("Only definitions accept kinds");
    }
    for (const auto* key : { "target", "signature", "startByte", "depth", "maxEdges", "maxNodes" }) {
        if (!graph && args.contains(key)) {
            return invalid(QStringLiteral("%1 requires callers or callees").arg(key));
        }
    }
    if ((!scope && (args.contains("include") || args.contains("exclude") || args.contains("maxFiles"))) ||
        (!names && args.contains("maxMatches")) ||
        (!outline && (args.contains("maxEntries") || args.contains("maxSignatureBytes"))))
    {
        return invalid("Filter or limit does not apply to this operation and scope");
    }
    PreparedGlobs globs;
    const auto error = globs.prepare(strings(args.value("include")), strings(args.value("exclude")), {});
    if (!error.isEmpty()) {
        return invalid(error);
    }
    const auto setDefault = [&](const QString& key, int value) {
        if (!args.contains(key)) {
            args.insert(key, value);
        }
    };
    if (scope) {
        setDefault("maxFiles", 256);
    }
    if (graph) {
        for (const auto* key : { "target", "signature" }) {
            if (args.contains(key)) {
                const auto text = args.value(key).toString().trimmed();
                if (text.isEmpty()) {
                    return invalid("Expected nonblank target and signature");
                }
                args.insert(key, text);
            }
        }
        if (args.contains("signature") && args.contains("startByte")) {
            return invalid("Select by signature or startByte, not both");
        }
        setDefault("depth", 1);
        setDefault("maxEdges", 256);
        setDefault("maxNodes", 128);
        args.insert("strategy", "call_graph");
        args.insert("fields", "calls");
    } else if (outline) {
        setDefault("maxEntries", 256);
        setDefault("maxSignatureBytes", 512);
        args.insert("strategy", "file_skeleton");
        args.insert("fields", "signatures");
    } else {
        QJsonArray kinds { "class", "function" };
        if (args.contains("kinds")) {
            const auto selected = args.value("kinds").toArray();
            if (selected.size() == 1) {
                kinds = selected;
            } else if (selected.first() == selected.last()) {
                return invalid("Duplicate definition kind");
            }
        }
        if (kinds.size() > batchLimit) {
            return invalid("Selected kinds exceed max-batch-queries");
        }
        args.insert("kinds", kinds);
        args.insert("strategy", kinds.size() == 1 ? "structural_search" : "batch_search");
        args.insert("fields", "names");
        setDefault("maxMatches", 100);
    }
    const bool dry = args.take("dryRun").toBool();
    auto plan = args;
    plan.remove("projectRoot");
    if (QJsonDocument(plan).toJson(QJsonDocument::Compact).size() > 16 * 1024) {
        return invalid("Normalized plan exceeds 16 KiB");
    }
    if (!dry) {
        return {};
    }
    auto reply = result("planned", "execute");
    reply.insert("plan", plan);
    return reply;
}

QJsonObject execute(const QJsonObject& arguments, const Workspace& workspace, const SearchStop& stop)
{
    auto plan = arguments;
    plan.remove("projectRoot");
    const auto strategy = plan.value("strategy").toString();
    const bool graph = strategy == "call_graph";
    const bool outline = strategy == "file_skeleton";
    QJsonObject data;
    const auto* grammar = LanguageRegistry::getLanguage(plan.value("language").toString());
    if (graph) {
        const auto scope = searchScope(plan, *grammar);
        auto raw = callGraph(plan, workspace, scope, *grammar, stop);
        if (const auto* error = std::get_if<QString>(&raw)) {
            data = failure("failed", *error);
        } else {
            data = std::get<QJsonObject>(std::move(raw));
        }
    } else if (outline) {
        const auto source =
            readWorkspaceFile(workspace, plan.value("file").toString(), [&] { return stop.requested(); });
        if (const auto* bytes = std::get_if<QByteArray>(&source)) {
            const auto tree = parseTree(*bytes, grammar->language, stop);
            data = tree ? fileSkeleton(ts_tree_root_node(tree.get()), *bytes, plan, stop)
                        : failure("failed", "Cannot parse source");
        } else {
            const auto* error = std::get_if<QString>(&source);
            data = failure("failed", error ? *error : QStringLiteral("Expected UTF-8 source"));
        }
    } else {
        data = definitions(plan, workspace, *grammar, stop);
    }
    if (data.contains("status")) {
        data.insert("plan", plan);
        return data;
    }
    QJsonObject evidence;
    const auto limits = data.value("limitsReached").toArray();
    bool empty = data.value("empty").toBool();
    bool unresolved = false;
    if (graph) {
        for (const auto* key : { "nodes", "edges", "ambiguous", "unresolved" }) {
            evidence.insert(key, data.value(key));
        }
        unresolved = !data.value("unresolved").toArray().isEmpty() || !data.value("ambiguous").toArray().isEmpty();
        empty = data.value("edges").toArray().isEmpty() && !unresolved;
    } else if (outline) {
        data.insert(
            "scope",
            QJsonObject { { "files", QJsonArray { plan.value("file") } },
                          { "treeBuilds", 1 },
                          { "filesTruncated", false } });
        evidence.insert("entries", data.value("entries"));
        empty = data.value("entries").toArray().isEmpty();
    } else {
        evidence.insert("items", data.value("items"));
    }
    const bool partial = data.value("incomplete").toBool() || data.value("hasSyntaxErrors").toBool();
    const bool clipped = data.value("truncated").toBool();
    const auto status = statusFor(partial, clipped, empty);
    QString next = "cite";
    if (partial) {
        next = "reportPartial";
    } else if (clipped) {
        next = "reportClipping";
    } else if (unresolved) {
        next = "separateUnresolved";
    }
    auto reply = result(status, next);
    reply.insert("plan", plan);
    reply.insert("scanned", data.value("scope"));
    reply.insert("evidence", evidence);
    reply.insert("limitsReached", limits);
    reply.insert("unresolvedDispatch", unresolved);
    reply.insert("clipped", clipped);
    reply.insert("hasSyntaxErrors", data.value("hasSyntaxErrors").toBool());
    if (!data.value("diagnostics").toArray().isEmpty()) {
        reply.insert("diagnostics", data.value("diagnostics"));
    }
    return reply;
}

} // namespace treemcp::SearchPlan
