#include "CallGraph.hpp"

#include "FileSkeleton.hpp"
#include "GraphIndex.hpp"
#include "LanguageRegistry.hpp"
#include "Matches.hpp"
#include "SearchProfile.hpp"
#include "Workspace.hpp"

#include <QJsonArray>

#include <algorithm>

namespace treemcp {
namespace {

class GraphResult {
public:
    explicit GraphResult(const Graph::Index& data) :
            index(data),
            args(data.arguments)
    {
    }

    QString reachedLimit() const
    {
        return limit;
    }

    QJsonObject expand(qsizetype root)
    {
        const bool incoming = args.value("operation") == "callers";
        const int depth = args.value("depth").toInt();
        addNode(root);
        QSet<qsizetype> frontier { root };
        for (int hop = 0; hop < depth && !frontier.isEmpty() && !full; ++hop) {
            QSet<QString> names;
            for (auto id : std::as_const(frontier)) {
                names.insert(index.functions.at(id).name.section(index.separator, -1));
            }
            QSet<qsizetype> next;
            QHash<const qsizetype*, bool> groupMatches;
            // Iterate in file and source order. A level never expands its own additions.
            for (qsizetype i = 0; i < index.sites.size(); ++i) {
                if (full || index.stop.requested()) {
                    break;
                }
                const auto& site = index.sites.at(i);
                if (!incoming && !frontier.contains(site.caller)) {
                    continue;
                }
                if (!site.reason.isEmpty()) {
                    if (!reported.contains(i) && (!incoming || relevant(site, frontier, names, groupMatches))) {
                        report(site);
                        reported.insert(i);
                    }
                    continue;
                }
                const auto target = site.candidates.first();
                if (incoming && !frontier.contains(target)) {
                    continue;
                }
                const auto other = incoming ? site.caller : target;
                const bool fresh = !ids.contains(other);
                if (!reserveSite() || (fresh && !addNode(other))) {
                    break;
                }
                QJsonObject edge { { "caller", ids.value(site.caller) },
                                   { "callee", ids.value(target) },
                                   { "spelling", site.spelling },
                                   { "range", nodeRange(site.range) } };
                if (!SingleFile::appendEntry(edges, edge, remaining)) {
                    if (fresh) {
                        nodes.removeLast();
                        ids.remove(other);
                    }
                    full = true;
                    break;
                }
                if (fresh) {
                    next.insert(other);
                }
            }
            frontier = std::move(next);
        }
        return { { "nodes", nodes },
                 { "edges", edges },
                 { "ambiguous", ambiguous },
                 { "unresolved", unresolved },
                 { "truncated", full || candidatesClipped } };
    }

private:
    const Graph::Index& index;
    const QJsonObject& args;
    QHash<qsizetype, qsizetype> ids;
    QSet<qsizetype> reported;
    QJsonArray nodes;
    QJsonArray edges;
    QJsonArray ambiguous;
    QJsonArray unresolved;
    bool full = false;
    bool candidatesClipped = false;
    QString limit = "graphOutput";
    qsizetype remaining = SingleFile::ENTRY_BUDGET;

    QJsonObject location(qsizetype id) const
    {
        const auto& fn = index.functions.at(id);
        return { { "qualifiedName", fn.name },
                 { "path", index.files.at(fn.file).path },
                 { "range", nodeRange(fn.range) } };
    }

    bool addNode(qsizetype id)
    {
        const bool atCapacity = nodes.size() >= args.value("maxNodes").toInt();
        if (atCapacity || !SingleFile::appendEntry(nodes, location(id), remaining)) {
            if (atCapacity) {
                limit = "maxNodes";
            }
            full = true;
            return false;
        }
        ids.insert(id, nodes.size() - 1);
        return true;
    }

    bool reserveSite()
    {
        full = edges.size() + ambiguous.size() + unresolved.size() >= args.value("maxEdges").toInt();
        if (full) {
            limit = "maxEdges";
        }
        return !full;
    }

    bool relevant(
        const Graph::Site& site,
        const QSet<qsizetype>& frontier,
        const QSet<QString>& names,
        QHash<const qsizetype*, bool>& groups) const
    {
        if (site.candidates.isEmpty()) {
            return names.contains(site.lookupName().section("::", -1).section('.', -1).section("->", -1));
        }
        // Exact module names and stems can share a first candidate. Cache
        // by the shared, immutable candidate list for this expansion instead.
        const auto group = site.candidates.constData();
        const auto found = groups.constFind(group);
        if (found != groups.cend()) {
            return *found;
        }
        const bool matches = std::any_of(site.candidates.cbegin(), site.candidates.cend(), [&](qsizetype candidate) {
            return frontier.contains(candidate);
        });
        groups.insert(group, matches);
        return matches;
    }

    void report(const Graph::Site& site)
    {
        if (!reserveSite()) {
            return;
        }
        QJsonObject issue { { "caller", location(site.caller) },
                            { "spelling", site.spelling },
                            { "range", nodeRange(site.range) },
                            { "reason", site.reason } };
        if (!site.candidates.isEmpty()) {
            QJsonArray candidates;
            for (const auto id : site.candidates) {
                if (candidates.size() == 8) {
                    break;
                }
                candidates.append(location(id));
            }
            const bool clipped = candidates.size() < site.candidates.size();
            issue.insert("candidates", candidates);
            issue.insert("candidatesTruncated", clipped);
            candidatesClipped |= clipped;
        }
        full = !SingleFile::appendEntry(site.candidates.isEmpty() ? unresolved : ambiguous, issue, remaining);
    }
};

// Select on the very tree that supplied the graph index. Never reopen the
// root between matching a displayed signature and resolving its byte offset.
QJsonObject selectRoot(const Graph::Index& index, TSNode root, const QByteArray& source, qsizetype& rootId)
{
    const auto& args = index.arguments;
    const auto target = args.value("target").toString();
    const auto signature = args.value("signature").toString();
    const int start = args.value("startByte").toInt(-1);
    const auto named = [&](const QString& name) {
        return name == target || name.section(index.separator, -1) == target;
    };
    QJsonArray candidates;
    bool clipped = false;
    const auto problem = [&](const QString& status, const QString& message) {
        return QJsonObject {
            { "status", status },          { "message", message },
            { "absenceSupported", false }, { "next", status == "ambiguous" ? "chooseTarget" : "refreshTarget" },
            { "candidates", candidates },  { "clipped", clipped }
        };
    };
    if (index.full || index.incomplete || ts_node_has_error(root)) {
        auto reply = problem("partial", "Cannot establish a unique definition in an incomplete root index");
        if (index.full) {
            reply.insert("limitsReached", QJsonArray { "index" });
            reply.insert("clipped", true);
        }
        return reply;
    }
    QList<qsizetype> matches;
    for (qsizetype id = 0; id < index.functions.size(); ++id) {
        const auto& fn = index.functions.at(id);
        if (named(fn.name) && (start < 0 || fn.range.start_byte == static_cast<uint32_t>(start))) {
            matches.append(id);
        }
    }
    if (matches.isEmpty()) {
        return problem("stale", "Missing definition or stale location");
    }
    if (matches.size() == 1 && signature.isEmpty()) {
        rootId = matches.first();
        return {};
    }
    // Candidate selection must not depend on the display budget of an outline.
    QHash<uint32_t, qsizetype> offsets;
    for (auto id : std::as_const(matches)) {
        offsets.insert(index.functions.at(id).range.start_byte, id);
    }
    int selected = 0;
    bool signatureClipped = false;
    auto options = args;
    options.insert("maxSignatureBytes", 2048);
    const auto candidate = [&](const Declaration& decl) {
        return decl.kind == "function" && offsets.contains(ts_node_start_byte(decl.range));
    };
    const auto issue = visitDeclarations(
        root,
        source,
        options,
        index.stop,
        [&](const Declaration& decl) {
            const auto offset = ts_node_start_byte(decl.range);
            const auto id = offsets.value(offset);
            if (decl.qualified != index.functions.at(id).name || decl.clipped) {
                signatureClipped = decl.clipped;
                clipped |= signatureClipped;
                return false;
            }
            offsets.remove(offset);
            const auto text = QString::fromUtf8(decl.signature);
            if (!signature.isEmpty() && text != signature && !text.endsWith(" " + signature)) {
                return !offsets.isEmpty();
            }
            ++selected;
            rootId = id;
            if (candidates.size() < 8) {
                candidates.append(QJsonObject { { "qualifiedName", decl.qualified },
                                                { "signature", text },
                                                { "startRow", qint64 { ts_node_start_point(decl.range).row } },
                                                { "startByte", qint64 { offset } } });
            } else {
                clipped = true;
            }
            return !offsets.isEmpty();
        },
        candidate);
    if (!offsets.isEmpty() || !issue.isEmpty()) {
        auto reply = problem("partial", "Cannot verify all candidate signatures");
        reply.insert("limitsReached", QJsonArray { signatureClipped ? "maxSignatureBytes" : "analysis" });
        return reply;
    }
    if (selected == 0) {
        return problem("stale", "No matching signature");
    }
    if (selected > 1) {
        return problem("ambiguous", "Multiple matching definitions");
    }
    return {};
}

} // namespace

SingleFile::Result callGraph(
    const QJsonObject& arguments,
    const Workspace& workspace,
    const FileScope& scope,
    const PreparedGlobs& globs,
    const LanguageDefinition& grammar,
    const SearchStop& stop)
{
    Graph::Index index(arguments, stop);
    const auto path = arguments.value("file").toString();
    const auto stopped = [&] { return stop.requested() || index.full; };
    int filesRead = 0;
    int treeBuilds = 0;
    bool syntaxErrors = false;
    bool clipped = false;
    bool filesClipped = false;
    qsizetype rootId = -1;
    QJsonObject selection;
    QJsonArray limits;
    QJsonArray scanned;
    QJsonArray diagnostics;
    qsizetype scopeBytes = 32 * 1024;
    qsizetype diagnosticBytes = 16 * 1024;
    const auto report = [&](const QString& file, const QString& message, ScanFailure) {
        index.incomplete = true;
        if (diagnostics.size() < 16) {
            const QJsonObject item { { "path", file }, { "message", message } };
            clipped |= !SingleFile::appendEntry(diagnostics, item, diagnosticBytes);
        } else {
            clipped = true;
        }
    };
    const auto collect = [&](const QString& file, const SourceRead& read) -> QString {
        if (const auto* error = std::get_if<QString>(&read)) {
            return *error;
        }
        const auto* bytes = std::get_if<QByteArray>(&read);
        if (!bytes) {
            return {};
        }
        ++filesRead;
        const auto [tree, parseError] = parseTree(*bytes, grammar.language, stop);
        if (!tree) {
            return parseError;
        }
        ++treeBuilds;
        const auto root = ts_tree_root_node(tree.get());
        if (ts_node_has_error(root)) {
            syntaxErrors = true;
            report(file, QStringLiteral("Syntax errors in source"), ScanFailure::File);
        }
        const auto issue = index.collect(file, *bytes, root);
        if (!issue.isEmpty()) {
            report(file, issue, ScanFailure::File);
            if (!limits.contains("analysis")) {
                limits.append("analysis");
            }
        }
        if (file == path) {
            selection = selectRoot(index, root, *bytes, rootId);
        }
        scopeBytes -= file.toUtf8().size() + 3;
        if (scopeBytes >= 0) {
            scanned.append(file);
        } else {
            filesClipped = true;
        }
        return {};
    };
    const auto error = collect(path, readWorkspaceFile(workspace, path, stopped));
    if (!error.isEmpty()) {
        return error;
    }
    const auto scanSummary = [&] {
        return QJsonObject { { "files", scanned },
                             { "filesTruncated", filesClipped },
                             { "filesRead", filesRead },
                             { "treeBuilds", treeBuilds } };
    };
    if (!selection.isEmpty()) {
        selection.insert("scanned", scanSummary());
        if (!limits.isEmpty()) {
            for (const auto key : selection.value("limitsReached").toArray()) {
                limits.append(key);
            }
            selection.insert("limitsReached", limits);
        }
        selection.insert("hasSyntaxErrors", syntaxErrors);
        if (!diagnostics.isEmpty()) {
            selection.insert("diagnostics", diagnostics);
        }
        return selection;
    }
    if (!scope.paths.isEmpty()) {
        int selected = 1;
        const auto scanError = scanWorkspace(
            workspace,
            scope,
            [&](const QString& file, SelectedFile entry) {
                if (file == path) {
                    return true;
                }
                if (selected >= arguments.value("maxFiles").toInt()) {
                    limits.append("maxFiles");
                    report(file, QStringLiteral("File budget reached before reading this file"), ScanFailure::Scope);
                    return false;
                }
                ++selected;
                const auto problem = collect(file, std::move(entry).read(stopped));
                if (!problem.isEmpty()) {
                    report(file, problem, ScanFailure::File);
                }
                return !stopped();
            },
            report,
            { 10000, stopped, &globs, true });
        if (!scanError.isEmpty()) {
            return scanError;
        }
    }
#ifdef TREEMCP_SEARCH_PROFILE
    SearchProfile::bufferBytes("graphIndexBytes", Graph::Index::BUDGET - index.remaining);
#endif
    index.resolve();
    GraphResult graph(index);
    auto output = graph.expand(rootId);
    output.insert("scope", scanSummary());
    if (index.full) {
        limits.append("index");
    }
    if (filesClipped || clipped) {
        limits.append("metadata");
    }
    if (output.value("truncated").toBool()) {
        limits.append(graph.reachedLimit());
    }
    output.insert("limitsReached", limits);
    output.insert("diagnostics", diagnostics);
    output.insert("hasSyntaxErrors", syntaxErrors);
    output.insert("incomplete", index.incomplete || index.full);
    output.insert("truncated", output.value("truncated").toBool() || index.full || filesClipped || clipped);
    return output;
}

} // namespace treemcp
