#include "Repository.hpp"

#include "FileSkeleton.hpp"
#include "LanguageRegistry.hpp"
#include "Matches.hpp"
#include "ModulePaths.hpp"
#include "SingleFile.hpp"

#include <QHash>
#include <QMap>

#include <algorithm>

namespace treemcp {
namespace {

struct Counts {
    int files = 0;
    int declarations = 0;

    void add(const ModuleImports::File& file)
    {
        ++files;
        declarations += file.declarations;
    }

    QJsonObject json() const
    {
        return { { "files", files }, { "declarations", declarations } };
    }
};

// Keep iterators into the completed counts. Comparing two ranks needs no
// map lookup, and only the visible prefix has to be sorted.
template<class T, class Score>
auto topEntries(const QHash<QString, T>& items, qsizetype maximum, Score score)
{
    QList<decltype(items.cbegin())> order;
    order.reserve(items.size());
    for (auto it = items.cbegin(); it != items.cend(); ++it) {
        order.append(it);
    }
    const auto size = std::min(maximum, order.size());
    std::partial_sort(order.begin(), order.begin() + size, order.end(), [&](const auto& a, const auto& b) {
        const auto left = score(a.value());
        const auto right = score(b.value());
        return left != right ? left > right : a.key() < b.key();
    });
    order.resize(size);
    return order;
}

QJsonObject evidence(const ModuleImports::Index& index, const ModuleImports::Import& site)
{
    QJsonObject item { { "source", index.files.at(site.source).path },
                       { "spelling", site.spelling },
                       { "range", nodeRange(site.range) },
                       { "kind", site.kind },
                       { "resolution", site.resolution() },
                       { "typeOnly", site.typeOnly },
                       { "sideEffect", site.sideEffect } };
    if (site.destination >= 0) {
        item.insert("destination", index.files.at(site.destination).path);
    }
    return item;
}

} // namespace

const LanguageDefinition* moduleGrammar(const QString& path, const LanguageDefinition* restriction)
{
    const auto suffix = path.mid(path.lastIndexOf('.'));
    if (restriction) {
        return restriction->extensions.contains(suffix) ? restriction : nullptr;
    }
    if (suffix == ".h") {
        return LanguageRegistry::getLanguage("cpp");
    }
    for (const auto& grammar : LanguageRegistry::getLanguages()) {
        if (grammar.extensions.contains(suffix)) {
            return &grammar;
        }
    }
    return nullptr;
}

Repository::Repository(const QJsonObject& options, const SearchStop& observer) :
        plan(options),
        index(observer),
        mapping(plan.value("operation") == "repository_map"),
        maxEntries(plan.value("maxEntries").toInt())
{
}

void Repository::limit(const QString& key)
{
    if (!limits.contains(key)) {
        limits.append(key);
    }
}

bool Repository::append(QJsonArray& list, const QJsonObject& item, int maximum, const QString& key)
{
    if (list.size() >= maximum) {
        limit(key);
    } else if (!SingleFile::appendEntry(list, item, remaining)) {
        limit("evidenceBytes");
    } else {
        return true;
    }
    return false;
}

QString Repository::collect(TSNode root, const QByteArray& source, const QString& path)
{
    auto options = plan;
    if (!options.contains("language")) {
        options.insert("language", moduleGrammar(path)->id);
    }
    const auto language = options.value("language").toString();
    auto issue = index.collect(root, source, path, language);
    const bool named = language == "java" || language == "kotlin" || language == "php" || language == "csharp";
    if (!index.full && (mapping || named)) {
        auto& file = index.files.last();
        const auto prefix =
            (language == "java" || language == "kotlin") && !file.domain.isEmpty() ? file.domain + "." : QString();
        const auto error = visitDeclarations(root, source, options, index.stop, [&](const Declaration& decl) {
            ++file.declarations;
            if (named) {
                index.provide(language + ":" + prefix + decl.qualified);
            }
            if (mapping && decl.kind == "function" && !ts_node_is_null(decl.body) &&
                (decl.name == "main" || (language == "csharp" && decl.name == "Main")))
            {
                ++entryCount;
                append(
                    entries,
                    { { "path", path },
                      { "qualifiedName", decl.qualified },
                      { "range", nodeRange(decl.identifier) },
                      { "inferred", true } },
                    maxEntries,
                    "maxEntries");
            }
            return !index.full && !index.stop.requested();
        });
        if (issue.isEmpty()) {
            issue = error;
        }
    }
    return index.full ? QStringLiteral("Module index budget reached") : issue;
}

QJsonObject Repository::inventory()
{
    Counts total;
    QMap<QString, Counts> languages;
    QHash<QString, Counts> directories;
    for (const auto& file : std::as_const(index.files)) {
        total.add(file);
        languages[file.language].add(file);
        auto directory = ModulePaths::directory(file.path);
        directories[directory.isEmpty() ? QStringLiteral(".") : directory.chopped(1)].add(file);
    }
    QJsonArray groups;
    for (auto it = languages.cbegin(); it != languages.cend(); ++it) {
        auto row = it->json();
        row.insert("language", it.key());
        groups.append(row);
    }

    // The scan groups sites by source. Collapse repeated imports from one file
    // while retaining the first spelling as a witness for each destination.
    struct Ranking {
        int count = 0;
        qsizetype example = -1;
        qsizetype lastSource = -1;
    };
    QHash<QString, Ranking> fanIn;
    int resolved = 0;
    for (qsizetype i = 0; i < index.imports.size() && !index.stop.requested(); ++i) {
        const auto& site = index.imports.at(i);
        if (site.destination < 0) {
            continue;
        }
        ++resolved;
        if (site.destination == site.source) {
            continue;
        }
        auto& rank = fanIn[index.files.at(site.destination).path];
        if (rank.lastSource != site.source) {
            ++rank.count;
            rank.lastSource = site.source;
            if (rank.example < 0) {
                rank.example = i;
            }
        }
    }
    const auto ranked = [&](const auto& items, auto score, auto detail) {
        QJsonArray rows;
        const auto order = topEntries(items, maxEntries, score);
        for (const auto& it : order) {
            auto row = detail(it.value());
            row.insert("path", it.key());
            if (!append(rows, row, maxEntries, "maxEntries")) {
                return rows;
            }
        }
        if (rows.size() < items.size()) {
            limit("maxEntries");
        }
        return rows;
    };
    const auto dirs = ranked(
        directories,
        [](Counts c) { return c.files; },
        [](Counts c) { return c.json(); });
    const auto modules = ranked(
        fanIn,
        [](Ranking r) { return r.count; },
        [&](Ranking r) {
            return QJsonObject { { "importers", r.count },
                                 { "example", evidence(index, index.imports.at(r.example)) } };
        });
    auto summary = total.json();
    summary.insert("static", true);
    summary.insert("languages", groups);
    summary.insert("directoryCount", directories.size());
    summary.insert("directories", dirs);
    summary.insert("entryPointCount", entryCount);
    summary.insert("entryPoints", entries);
    summary.insert("importCount", index.imports.size());
    summary.insert("resolvedImportCount", resolved);
    summary.insert("referencedModuleCount", fanIn.size());
    summary.insert("frequentlyReferenced", modules);
    return summary;
}

QJsonObject Repository::dependencies(QJsonObject& data)
{
    if (index.files.isEmpty()) {
        return {};
    }
    const bool reverse = plan.value("direction") == "reverse";
    const int depth = plan.value("depth").toInt();
    const auto destination = plan.value("destination").toString();
    const auto target = index.targets.value("file:" + destination, -1);
    if (!destination.isEmpty() && target < 0) {
        data.insert("incomplete", true);
        auto diagnostics = data.value("diagnostics").toArray();
        if (diagnostics.size() < 16) {
            diagnostics.append(
                QJsonObject { { "path", destination }, { "message", "Destination outside scanned modules" } });
            data.insert("diagnostics", diagnostics);
        } else {
            limit("metadata");
        }
    }

    struct Node {
        QList<qsizetype> sites;
        int hops = -1;
        qsizetype previous = -1;
        qsizetype edge = -1;
    };
    QList<Node> nodes(index.files.size());
    for (qsizetype i = 0; i < index.imports.size() && !index.stop.requested(); ++i) {
        const auto& site = index.imports.at(i);
        const auto from = reverse ? site.destination : site.source;
        if (from >= 0) {
            nodes[from].sites.append(i);
        }
    }

    QJsonArray modules, imports;
    QList<qsizetype> pending;
    const auto discover = [&](qsizetype id, int hops, qsizetype previous, qsizetype edge) {
        const auto& file = index.files.at(id);
        if (!append(
                modules,
                { { "path", file.path }, { "language", file.language }, { "hops", hops } },
                plan.value("maxNodes").toInt(),
                "maxNodes"))
        {
            return false;
        }
        nodes[id].hops = hops;
        nodes[id].previous = previous;
        nodes[id].edge = edge;
        pending.append(id);
        return true;
    };
    discover(0, 0, -1, -1);
    for (qsizetype i = 0; i < pending.size() && limits.isEmpty() && !index.stop.requested(); ++i) {
        const auto id = pending.at(i);
        const auto hops = nodes.at(id).hops;
        if (hops == depth || (target >= 0 && nodes.at(target).hops >= 0)) {
            break;
        }
        for (const auto pos : nodes.at(id).sites) {
            const auto& site = index.imports.at(pos);
            const auto next = reverse ? site.source : site.destination;
            if (index.stop.requested() ||
                !append(imports, evidence(index, site), plan.value("maxEdges").toInt(), "maxEdges"))
            {
                break;
            }
            if (next >= 0 && nodes.at(next).hops < 0 && !discover(next, hops + 1, id, imports.size() - 1)) {
                imports.removeLast();
                break;
            }
            if (next >= 0 && next == target) {
                break;
            }
        }
    }
    QJsonObject result { { "modules", modules }, { "imports", imports } };
    if (!destination.isEmpty()) {
        QJsonArray path;
        const bool found = target >= 0 && nodes.at(target).hops >= 0;
        if (found) {
            for (auto at = target; at != 0; at = nodes.at(at).previous) {
                path.prepend(nodes.at(at).edge);
            }
        }
        result.insert("pathFound", found);
        result.insert("edgePath", path);
        data.insert("empty", !found && imports.isEmpty());
    } else {
        data.insert("empty", imports.isEmpty());
    }
    return result;
}

void Repository::finish(QJsonObject& data)
{
    index.resolve();
    const auto result = mapping ? QJsonObject { { "inventory", inventory() } } : dependencies(data);
    if (!limits.isEmpty()) {
        auto reached = data.value("limitsReached").toArray();
        for (const auto& key : std::as_const(limits)) {
            if (!reached.contains(key)) {
                reached.append(key);
            }
        }
        data.insert("truncated", true);
        data.insert("limitsReached", reached);
    }
    data.insert("evidence", result);
}

} // namespace treemcp
