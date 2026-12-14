#include "CallGraph.hpp"

#include "GraphIndex.hpp"
#include "LanguageRegistry.hpp"
#include "Matches.hpp"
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

    QJsonObject expand(qsizetype root)
    {
        const bool incoming = args.value("direction") == "callers";
        const int depth = args.value("depth").toInt();
        addNode(root);
        QSet<qsizetype> frontier { root };
        for (int hop = 0; hop < depth && !frontier.isEmpty() && !full; ++hop) {
            QSet<QString> names;
            for (auto id : std::as_const(frontier)) {
                names.insert(index.functions.at(id).name.section(index.separator, -1));
            }
            QSet<qsizetype> next;
            QHash<qsizetype, bool> groupMatches;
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
                 { "truncated", full || candidatesClipped },
                 { "direction", args.value("direction") },
                 { "depth", depth } };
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
        if (nodes.size() >= args.value("maxNodes").toInt() || !SingleFile::appendEntry(nodes, location(id), remaining))
        {
            full = true;
            return false;
        }
        ids.insert(id, nodes.size() - 1);
        return true;
    }

    bool reserveSite()
    {
        full = edges.size() + ambiguous.size() + unresolved.size() >= args.value("maxEdges").toInt();
        return !full;
    }

    bool relevant(
        const Graph::Site& site,
        const QSet<qsizetype>& frontier,
        const QSet<QString>& names,
        QHash<qsizetype, bool>& groups) const
    {
        if (site.candidates.isEmpty()) {
            return names.contains(site.spelling.section("::", -1).section('.', -1).section("->", -1));
        }
        // Definitions belong to one lookup group. Repeated calls to an
        // overloaded function share this test even with thousands of candidates.
        const auto first = site.candidates.first();
        const auto found = groups.constFind(first);
        if (found != groups.cend()) {
            return *found;
        }
        const bool matches = std::any_of(site.candidates.cbegin(), site.candidates.cend(), [&](qsizetype candidate) {
            return frontier.contains(candidate);
        });
        groups.insert(first, matches);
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
    const LanguageDefinition& grammar,
    const SearchStop& stop)
{
    Graph::Index index(arguments, stop);
    const auto path = arguments.value("path").toString();
    const auto stopped = [&] { return stop.requested() || index.full; };
    int filesRead = 0;
    int treeBuilds = 0;
    bool syntaxErrors = false;
    bool clipped = false;
    bool filesClipped = false;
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
            return QStringLiteral("Expected UTF-8 source");
        }
        ++filesRead;
        const auto tree = parseTree(*bytes, grammar.language, stop);
        ++treeBuilds;
        if (!tree) {
            return QStringLiteral("Cannot parse source");
        }
        const auto root = ts_tree_root_node(tree.get());
        if (ts_node_has_error(root)) {
            syntaxErrors = true;
            report(file, QStringLiteral("Syntax errors in source"), ScanFailure::File);
        }
        index.collect(file, *bytes, root);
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
    const auto name = arguments.value("qualifiedName").toString();
    const int start = arguments.value("startByte").toInt(-1);
    qsizetype rootId = -1;
    for (qsizetype id = 0; id < index.functions.size(); ++id) {
        const auto& fn = index.functions.at(id);
        if (fn.name == name && (start < 0 || fn.range.start_byte == static_cast<uint32_t>(start))) {
            if (rootId >= 0) {
                return QStringLiteral("Ambiguous definition. Pass range.startByte from file_skeleton as startByte");
            }
            rootId = id;
        }
    }
    if (index.full && (rootId < 0 || start < 0)) {
        return QStringLiteral("Definition index limit exceeded. Narrow the root file or specify startByte");
    }
    if (rootId < 0) {
        return QStringLiteral(
            "Stale or missing definition. Check the grammar, path, qualifiedName and startByte with file_skeleton");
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
                    clipped = true;
                    report(file, QStringLiteral("Graph file limit exceeded"), ScanFailure::Scope);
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
            { 10000, stopped, nullptr, true });
        if (!scanError.isEmpty()) {
            return scanError;
        }
    }
    index.resolve();
    GraphResult graph(index);
    auto output = graph.expand(rootId);
    output.insert(
        "scope",
        QJsonObject { { "files", scanned },
                      { "filesTruncated", filesClipped },
                      { "filesRead", filesRead },
                      { "treeBuilds", treeBuilds } });
    output.insert("diagnostics", diagnostics);
    output.insert("hasSyntaxErrors", syntaxErrors);
    output.insert("incomplete", index.incomplete || index.full);
    output.insert("truncated", output.value("truncated").toBool() || index.full || filesClipped || clipped);
    return output;
}

} // namespace treemcp
