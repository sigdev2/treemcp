#include "CallGraph.hpp"

#include "DeclarationSelector.hpp"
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
            DeclarationSelector selector(arguments, index.separator);
            for (qsizetype id = 0; id < index.functions.size(); ++id) {
                const auto& fn = index.functions.at(id);
                selector.consider(id, fn.name, fn.range);
            }
            selection = selector.finish(root, *bytes, stop, index.full, index.incomplete, rootId);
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
