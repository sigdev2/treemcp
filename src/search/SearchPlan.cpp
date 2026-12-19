#include "SearchPlan.hpp"

#include "CallGraph.hpp"
#include "Definitions.hpp"
#include "FileMetrics.hpp"
#include "FileSkeleton.hpp"
#include "LanguageRegistry.hpp"
#include "Matches.hpp"
#include "NodeAt.hpp"
#include "SingleFile.hpp"
#include "Workspace.hpp"
#include "WorkspaceFilter.hpp"

#include <QJsonArray>
#include <QJsonDocument>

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

FileScope searchScope(const QJsonObject& plan, const LanguageDefinition& grammar)
{
    return { strings(plan.value("scope")),
             strings(plan.value("include")),
             strings(plan.value("exclude")),
             grammar.extensions };
}

// Keep the selected file prefix independent of worker completion order.
template<class Collector>
QJsonObject scan(
    const QJsonObject& plan,
    const Workspace& workspace,
    const LanguageDefinition& grammar,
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
            // Scoped searches skip binary entries. readWorkspaceFile rejects them for explicit files.
            return;
        }
        ++filesRead;
        const auto [tree, parseError] = parseTree(*source, grammar.language, stop);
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
            partial |= plan.value("operation") == "metrics";
            diagnose(path, issue);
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
                return !stop.requested() && !search.finished();
            },
            report,
            { plan.value("maxFiles").toInt(), [&] { return stop.requested(); }, &globs, true });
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
    auto data = scan(plan, workspace, grammar, globs, stop, search);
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
    data.insert("items", items);
    data.insert("limitsReached", limits);
    data.insert("incomplete", incomplete);
    data.insert("truncated", clipped);
    data.insert("empty", empty);
    return data;
}

} // namespace

QStringList operations()
{
    return { "outline", "callers", "callees", "definitions", "node_at", "metrics" };
}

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
    const bool lookup = op == "node_at";
    const bool outline = op == "outline";
    const bool graph = op == "callers" || op == "callees";
    const bool names = op == "definitions";
    const bool metrics = op == "metrics";
    const bool file = args.contains("file");
    const bool scope = args.contains("scope");
    const auto invalid = [](const QString& message) { return failure("invalid", message); };
    if ((graph && (!file || !scope || !args.contains("target"))) || ((outline || lookup) && (!file || scope)) ||
        ((names || metrics) && file == scope))
    {
        return invalid(
            "Calls require file, scope and target. Outline and node_at require file only. Definitions and metrics take either file or scope.");
    }
    if (lookup) {
        const bool point = args.contains("row") && args.contains("column");
        if (language.isEmpty() || (args.contains("row") != args.contains("column")) ||
            point == args.contains("startByte"))
        {
            return invalid("node_at requires language and either startByte or both row and column");
        }
    }
    for (const auto* key : { "row", "column", "maxAncestors", "maxChildren", "maxTextBytes" }) {
        if (!lookup && args.contains(key)) {
            return invalid(QStringLiteral("%1 requires node_at").arg(key));
        }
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
    if (!names && (args.contains("kinds") || args.contains("name") || (!metrics && args.contains("details")))) {
        return invalid("Only definitions accept kinds or name. Details require definitions or metrics");
    }
    if (!lookup && !graph && args.contains("startByte")) {
        return invalid("startByte requires node_at, callers or callees");
    }
    for (const auto* key : { "target", "signature", "depth", "maxEdges", "maxNodes" }) {
        if (!graph && args.contains(key)) {
            return invalid(QStringLiteral("%1 requires callers or callees").arg(key));
        }
    }
    if ((!scope && (args.contains("include") || args.contains("exclude") || args.contains("maxFiles"))) ||
        (!names && args.contains("maxMatches")) ||
        (!outline && !(metrics && args.value("details").toBool()) && args.contains("maxEntries")) ||
        (!outline && !(names && args.value("details").toBool()) && args.contains("maxSignatureBytes")))
    {
        return invalid("Filter or limit does not apply to this operation and scope");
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
    } else if (lookup) {
        setDefault("maxAncestors", 8);
        setDefault("maxChildren", 0);
        setDefault("maxTextBytes", 0);
        args.insert("strategy", "node_at");
        args.insert("fields", "syntax");
    } else if (metrics) {
        args.insert("strategy", "file_metrics");
        args.insert("fields", args.value("details").toBool() ? "functions" : "summary");
        if (args.value("details").toBool()) {
            setDefault("maxEntries", 256);
        }
    } else if (outline) {
        setDefault("maxEntries", 256);
        setDefault("maxSignatureBytes", 512);
        args.insert("strategy", "file_skeleton");
        args.insert("fields", "signatures");
    } else if (names) {
        const auto available = Definitions::kinds(language);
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
        args.insert("kinds", kinds);
        args.insert("strategy", kinds.size() == 1 ? "structural_search" : "batch_search");
        args.insert("templateVersion", Definitions::VERSION);
        if (args.value("details").toBool()) {
            args.insert("fields", "signatures");
            setDefault("maxSignatureBytes", 512);
        } else {
            args.insert("fields", "names");
        }
        setDefault("maxMatches", 100);
    } else {
        return failure("unsupported", "Unsupported symbol_search operation");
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
    const auto strategy = plan.value("strategy").toString();
    const bool graph = strategy == "call_graph";
    const bool lookup = strategy == "node_at";
    const bool outline = strategy == "file_skeleton";
    const bool metrics = strategy == "file_metrics";
    QJsonObject data;
    const auto* grammar = LanguageRegistry::getLanguage(plan.value("language").toString());
    // Both modes compile filters on a worker. A preview never opens a project.
    PreparedGlobs globs;
    const auto globError =
        globs.prepare(strings(plan.value("include")), strings(plan.value("exclude")), [&] { return stop.requested(); });
    if (!globError.isEmpty()) {
        return failure("invalid", globError);
    }
    if (plan.take("dryRun").toBool()) {
        auto reply = result("planned", "execute");
        reply.insert("plan", plan);
        return reply;
    }
    if (!workspace) {
        return failure("failed", "Missing workspace");
    }
    if (graph) {
        const auto scope = searchScope(plan, *grammar);
        auto raw = callGraph(plan, *workspace, scope, globs, *grammar, stop);
        if (const auto* error = std::get_if<QString>(&raw)) {
            data = failure("failed", *error);
        } else {
            data = std::get<QJsonObject>(std::move(raw));
        }
    } else if (outline || lookup) {
        const auto source =
            readWorkspaceFile(*workspace, plan.value("file").toString(), [&] { return stop.requested(); });
        if (const auto* bytes = std::get_if<QByteArray>(&source)) {
            if (lookup) {
                data = nodeAt(*bytes, grammar->language, plan, stop);
            } else {
                const auto [tree, parseError] = parseTree(*bytes, grammar->language, stop);
                data = tree ? fileSkeleton(ts_tree_root_node(tree.get()), *bytes, plan, stop)
                            : failure("failed", parseError);
            }
        } else {
            const auto* error = std::get_if<QString>(&source);
            data = failure("failed", error ? *error : QStringLiteral("Expected UTF-8 source"));
        }
    } else if (metrics) {
        FileMetrics search(plan, stop);
        data = scan(plan, *workspace, *grammar, globs, stop, search);
        if (!data.contains("status")) {
            search.finish(data);
        }
    } else if (strategy == "structural_search" || strategy == "batch_search") {
        data = definitions(plan, *workspace, *grammar, globs, stop);
    } else {
        return failure("unsupported", "Unsupported search strategy");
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
    } else if (outline || lookup) {
        data.insert(
            "scope",
            QJsonObject { { "files", QJsonArray { plan.value("file") } },
                          { "filesRead", 1 },
                          { "treeBuilds", 1 },
                          { "filesTruncated", false } });
        if (lookup) {
            evidence = data.value("evidence").toObject();
        } else {
            if (data.contains("issue")) {
                data.insert(
                    "diagnostics",
                    QJsonArray { QJsonObject { { "path", plan.value("file") }, { "message", data.value("issue") } } });
            }
            evidence.insert("entries", data.value("entries"));
            empty = data.value("entries").toArray().isEmpty();
        }
    } else if (metrics) {
        evidence = data.value("evidence").toObject();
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
