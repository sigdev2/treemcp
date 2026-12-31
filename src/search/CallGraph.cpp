#include "CallGraph.hpp"

#include "DeclarationSelector.hpp"
#include "GraphIndex.hpp"
#include "LanguageRegistry.hpp"
#include "Matches.hpp"
#include "ModulePaths.hpp"
#include "ScanMetadata.hpp"
#include "SearchProfile.hpp"
#include "Workspace.hpp"

#include <QJsonArray>
#include <QJsonDocument>

#include <algorithm>
#include <vector>

namespace treemcp {
namespace {

struct Change {
    QString status = "skipped";
    qsizetype id = -1;
};

Change mapRange(const QJsonObject& change, const Graph::Index& index, qsizetype begin, const QByteArray& bytes)
{
    const auto start = change.value("startByte").toInt();
    const auto end = change.value("endByte").toInt(start);
    const auto boundary = [&](int pos) { return pos == bytes.size() || (bytes.at(pos) & 0xc0) != 0x80; };
    if (end > bytes.size() || !boundary(start) || !boundary(end)) {
        return { "stale" };
    }
    const bool range = change.contains("endByte");
    Change best { range ? "unmapped" : "stale" };
    auto width = UINT32_MAX;
    for (auto i = begin; i < index.functions.size() && !index.stop.requested(); ++i) {
        const auto& fn = index.functions.at(i);
        if (fn.synthetic) {
            continue;
        }
        const auto& span = fn.range;
        const bool match = range
            ? span.start_byte <= static_cast<uint32_t>(start) && span.end_byte >= static_cast<uint32_t>(end)
            : span.start_byte == static_cast<uint32_t>(start);
        if (match && span.end_byte - span.start_byte <= width) {
            const auto length = span.end_byte - span.start_byte;
            best = length == width ? Change { "ambiguous" } : Change { "mapped", i };
            width = length;
        }
    }
    return best;
}

void mapChanges(
    QList<Change>& roots,
    const QJsonArray& changes,
    const QString& file,
    const Graph::Index& index,
    qsizetype begin,
    TSNode root,
    const QByteArray& bytes,
    bool incomplete)
{
    std::vector<DeclarationSelector> selectors;
    std::vector<qsizetype> positions;
    QList<std::pair<qsizetype, qsizetype>> duplicates;
    for (qsizetype i = 0; i < changes.size() && !index.stop.requested(); ++i) {
        const auto item = changes.at(i).toObject();
        if (item.value("file") != file || item.value("deleted").toBool()) {
            continue;
        }
        if (incomplete) {
            roots[i] = { "partial" };
            continue;
        }
        // At most sixteen changes. Keep their original positions even if
        // selectors from other files occur between identical requests.
        qsizetype first = 0;
        while (first < i && changes.at(first) != item) {
            ++first;
        }
        if (first < i) {
            duplicates.append({ i, first });
        } else if (item.contains("target")) {
            selectors.emplace_back(item);
            positions.push_back(i);
        } else {
            roots[i] = mapRange(item, index, begin, bytes);
        }
    }
    if (!selectors.empty()) {
        for (auto i = begin; i < index.functions.size() && !index.stop.requested(); ++i) {
            const auto& fn = index.functions.at(i);
            if (!fn.synthetic) {
                for (auto& selector : selectors) {
                    selector.consider(i, fn.name, fn.localName(), fn.range);
                }
            }
        }
        DeclarationSelector::resolve(selectors, root, bytes, index.arguments, index.stop);
        for (std::size_t i = 0; i < positions.size(); ++i) {
            qsizetype id = -1;
            const auto error = selectors[i].result(false, false, id);
            roots[positions[i]] =
                error.isEmpty() ? Change { "mapped", id } : Change { error.value("status").toString() };
        }
    }
    for (const auto& [pos, first] : std::as_const(duplicates)) {
        roots[pos] = roots.at(first);
    }
}

class GraphResult {
public:
    explicit GraphResult(const Graph::Index& data) :
            index(data),
            args(data.arguments)
    {
    }

    QJsonObject expand(const QList<Change>& roots, ScanMetadata& metadata)
    {
        const bool incoming = args.value("operation") != "callees";
        const int depth = args.value("depth").toInt();
        auto frontier = addRoots(roots);
        for (int hop = 0; hop < depth && !frontier.isEmpty() && !full && !index.stop.requested(); ++hop) {
            frontier = expandLevel(frontier, incoming);
        }
        return finish(roots, metadata);
    }

private:
    const Graph::Index& index;
    const QJsonObject& args;
    QHash<qsizetype, qsizetype> ids;
    QSet<qsizetype> seenFiles;
    QJsonArray affectedFiles;
    QJsonArray routes;
    QList<qsizetype> parentEdges;
    QSet<qsizetype> reported;
    QJsonArray changes;
    QJsonArray nodes;
    QJsonArray edges;
    QJsonArray ambiguous;
    QJsonArray unresolved;
    bool full = false;
    bool candidatesClipped = false;
    QString limit = "graphOutput";
    qsizetype remaining = SingleFile::ENTRY_BUDGET;

    QSet<qsizetype> addRoots(const QList<Change>& roots)
    {
        QSet<qsizetype> frontier;
        for (const auto& change : roots) {
            auto status = change.status;
            if (change.id >= 0 && !ids.contains(change.id)) {
                if (!full && addNode(change.id)) {
                    frontier.insert(change.id);
                } else {
                    status = "clipped";
                }
            }
            if (args.contains("changes")) {
                QJsonObject item { { "status", status } };
                if (status == "mapped") {
                    item.insert("node", ids.value(change.id));
                }
                SingleFile::appendEntry(changes, item, remaining);
            }
        }
        return frontier;
    }

    QSet<qsizetype> expandLevel(const QSet<qsizetype>& frontier, bool incoming)
    {
        QSet<QString> names;
        if (incoming) {
            for (auto id : frontier) {
                const auto name = index.functions.at(id).localName().toString();
                names.insert(index.language == "php" ? ModulePaths::phpKey(name) : name);
            }
        }
        QSet<qsizetype> next;
        QHash<const qsizetype*, bool> groupMatches;
        // Iterate in file and source order. A level never expands its own additions.
        for (qsizetype i = 0; i < index.sites.size() && !full && !index.stop.requested(); ++i) {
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
            if (!incoming || frontier.contains(target)) {
                addEdge(site, target, incoming ? site.caller : target, next);
            }
        }
        return next;
    }

    void addEdge(const Graph::Site& site, qsizetype target, qsizetype other, QSet<qsizetype>& next)
    {
        if (!reserveSite()) {
            return;
        }
        // Commit the edge and its new endpoint with the shortest-path evidence together.
        const QJsonObject edge { { "caller", ids.value(site.caller, nodes.size()) },
                                 { "callee", ids.value(target, nodes.size()) },
                                 { "spelling", site.spelling },
                                 { "range", nodeRange(site.range) } };
        if (!SingleFile::appendEntry(edges, edge, remaining)) {
            full = true;
            return;
        }
        if (!ids.contains(other)) {
            if (!addNode(other, edges.size() - 1)) {
                edges.removeLast();
                return;
            }
            next.insert(other);
        }
    }

    QJsonObject finish(const QList<Change>& roots, ScanMetadata& metadata)
    {
        QJsonObject result { { "nodes", nodes },
                             { "edges", edges },
                             { "ambiguous", ambiguous },
                             { "unresolved", unresolved } };
        if (args.contains("changes")) {
            result.insert("changes", changes);
        }
        if (args.value("operation") == "tests") {
            result.insert("tests", routes);
            result.insert("hints", hints(roots.first().id));
        } else if (args.value("impact").toBool()) {
            result.insert("impact", routes);
            result.insert("affectedFiles", affectedFiles);
        }
        if (full || candidatesClipped) {
            metadata.clip(limit);
        }
        return result;
    }

    QJsonObject location(qsizetype id) const
    {
        const auto& fn = index.functions.at(id);
        return { { "qualifiedName", fn.name },
                 { "path", index.files.at(fn.file).path },
                 { "range", nodeRange(fn.range) } };
    }

    bool addNode(qsizetype id, qsizetype parent = -1)
    {
        const bool atCapacity = nodes.size() >= args.value("maxNodes").toInt();
        if (atCapacity || !SingleFile::appendEntry(nodes, location(id), remaining)) {
            if (atCapacity) {
                limit = "maxNodes";
            }
            full = true;
            return false;
        }
        if (index.includeTests) {
            if (!addRoute(index.functions.at(id), parent)) {
                nodes.removeLast();
                full = true;
                return false;
            }
            parentEdges.append(parent);
        }
        ids.insert(id, nodes.size() - 1);
        return true;
    }

    bool addRoute(const Graph::Function& fn, qsizetype edge)
    {
        const bool tests = args.value("operation") == "tests";
        if (tests && (fn.testKind.isEmpty() || edge < 0)) {
            return true;
        }
        // The first edge reaching a definition in breadth-first order gives
        // a shortest path to the nearest root, including in cyclic graphs.
        QJsonArray path;
        while (edge >= 0) {
            path.append(edge);
            const auto callee = edges.at(edge).toObject().value("callee").toInt();
            edge = parentEdges.at(callee);
        }
        const auto reason = path.isEmpty() ? "root" : path.size() == 1 ? "direct" : tests ? "helper" : "transitive";
        QJsonObject item { { "node", nodes.size() - 1 },
                           { "hops", path.size() },
                           { "edgePath", path },
                           { "reason", reason } };
        const auto& file = index.files.at(fn.file).path;
        const bool newFile = !tests && !seenFiles.contains(fn.file);
        if (tests) {
            item.insert("detection", fn.testKind);
        } else if (newFile) {
            remaining -= QJsonDocument(QJsonArray { file }).toJson(QJsonDocument::Compact).size();
        }
        if (!SingleFile::appendEntry(routes, item, remaining)) {
            return false;
        }
        if (newFile) {
            affectedFiles.append(file);
        }
        seenFiles.insert(fn.file);
        return true;
    }

    QJsonArray hints(qsizetype rootId)
    {
        QJsonArray result;
        if (full || rootId < 0) {
            return result;
        }
        const auto& root = index.functions.at(rootId);
        const auto target = root.localName().toString();
        const auto stem = index.files.at(root.file).path.section('/', -1).section('.', 0, -2);
        for (qsizetype id = 0; id < index.functions.size() && !index.stop.requested(); ++id) {
            const auto& fn = index.functions.at(id);
            if (fn.testKind.isEmpty() || ids.contains(id)) {
                continue;
            }
            const auto name = fn.localName();
            const auto& file = index.files.at(fn.file).path;
            const auto base = file.section('/', -1).section('.', 0, -2);
            QJsonObject hint;
            if (name == "test_" + target || name.compare("test" + target, Qt::CaseInsensitive) == 0) {
                hint = location(id);
                hint.insert("reason", "name");
            } else if (
                !seenFiles.contains(fn.file) &&
                (base == "test_" + stem || base == stem + "_test" || base == stem + ".test" || base == stem + ".spec" ||
                 base == stem + "Test"))
            {
                hint = { { "path", file }, { "reason", "file" } };
                seenFiles.insert(fn.file);
            } else {
                continue;
            }
            if (nodes.size() + result.size() >= args.value("maxNodes").toInt()) {
                limit = "maxNodes";
                full = true;
                break;
            }
            if (!SingleFile::appendEntry(result, hint, remaining)) {
                full = true;
                break;
            }
        }
        return result;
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
            return names.contains(site.lookupName(index.language).section("::", -1).section('.', -1).section("->", -1));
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
    const auto changes = arguments.value("changes").toArray();
    QList<Change> roots(changes.size());
    QSet<QString> visited;
    const auto stopped = [&] { return stop.requested() || index.full; };
    ScanMetadata metadata;
    qsizetype rootId = -1;
    QJsonObject selection;
    const auto collect = [&](const QString& file, const SourceRead& read, bool defining) -> QString {
        if (const auto* error = std::get_if<QString>(&read)) {
            return *error;
        }
        const auto* bytes = std::get_if<QByteArray>(&read);
        if (!bytes) {
            return {};
        }
        ++metadata.filesRead;
        const auto [tree, parseError] = parseTree(*bytes, grammar.language, stop);
        if (!tree) {
            return parseError;
        }
        const auto root = ts_tree_root_node(tree.get());
        const bool syntaxErrors = ts_node_has_error(root);
        metadata.parsed(file, syntaxErrors);
        const auto begin = index.functions.size();
        const auto issue = index.collect(file, *bytes, root);
        metadata.analysis(file, issue);
        if (file == path) {
            DeclarationSelector selector(arguments);
            for (qsizetype id = 0; id < index.functions.size(); ++id) {
                const auto& fn = index.functions.at(id);
                if (!fn.synthetic) {
                    selector.consider(id, fn.name, fn.localName(), fn.range);
                }
            }
            if (!index.full && !metadata.incomplete) {
                DeclarationSelector::resolve({ &selector, 1 }, root, *bytes, arguments, stop);
            }
            selection = selector.result(index.full, metadata.incomplete, rootId);
            if (selection.isEmpty()) {
                roots.append({ "mapped", rootId });
            }
        } else if (defining) {
            mapChanges(
                roots,
                changes,
                file,
                index,
                begin,
                root,
                *bytes,
                index.full || syntaxErrors || !issue.isEmpty());
        }
        return {};
    };
    const auto reserveFile = [&](const QString& file) {
        if (visited.size() >= arguments.value("maxFiles").toInt()) {
            metadata.report(
                file,
                QStringLiteral("File budget reached before reading this file"),
                ScanFailure::FileLimit);
            return false;
        }
        visited.insert(file);
        return true;
    };
    if (changes.isEmpty()) {
        reserveFile(path);
        const auto error = collect(path, readWorkspaceFile(workspace, path, stopped), true);
        if (!error.isEmpty()) {
            return error;
        }
    } else {
        for (qsizetype i = 0; i < changes.size(); ++i) {
            const auto item = changes.at(i).toObject();
            const auto file = item.value("file").toString();
            if (item.value("deleted").toBool()) {
                roots[i].status = "deleted";
                continue;
            }
            if (visited.contains(file) || stopped() || !reserveFile(file)) {
                continue;
            }
            const auto error = collect(file, readWorkspaceFile(workspace, file, stopped), true);
            if (!error.isEmpty()) {
                metadata.report(file, error);
                for (qsizetype j = i; j < changes.size(); ++j) {
                    if (changes.at(j).toObject().value("file") == file) {
                        roots[j].status = "stale";
                    }
                }
            }
        }
        for (const auto& change : std::as_const(roots)) {
            metadata.incomplete |= change.id < 0;
        }
    }
    if (!selection.isEmpty()) {
        return metadata.finishSelection(std::move(selection));
    }
    if (!scope.paths.isEmpty() && !stopped() &&
        std::any_of(roots.cbegin(), roots.cend(), [](const Change& change) { return change.id >= 0; }))
    {
        const auto scanError = scanWorkspace(
            workspace,
            scope,
            [&](const QString& file, SelectedFile entry) {
                if (visited.contains(file)) {
                    return true;
                }
                if (!reserveFile(file)) {
                    return false;
                }
                const auto problem = collect(file, std::move(entry).read(stopped), false);
                if (!problem.isEmpty()) {
                    metadata.report(file, problem);
                }
                return !stopped();
            },
            metadata.reporter(),
            { 10000, stopped, &globs, true });
        if (!scanError.isEmpty()) {
            return scanError;
        }
    }
#ifdef TREEMCP_SEARCH_PROFILE
    SearchProfile::bufferBytes("graphIndexBytes", Graph::Index::BUDGET - index.remaining);
#endif
    index.resolve();
    if (index.full) {
        metadata.incomplete = true;
        metadata.clip("index");
    }
    auto output = GraphResult(index).expand(roots, metadata);
    return metadata.finish(std::move(output));
}

} // namespace treemcp
