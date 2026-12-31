#include "FileGroup.hpp"

#include "DeclarationSource.hpp"
#include "FileSkeleton.hpp"
#include "LanguageRegistry.hpp"
#include "Matches.hpp"
#include "SearchResult.hpp"
#include "SingleFile.hpp"
#include "Workspace.hpp"

#include <QJsonArray>
#include <QJsonDocument>

#include <algorithm>
#include <utility>

namespace treemcp::FileGroup {
namespace {

struct Parse {
    QString language;
    QList<qsizetype> positions;
};

struct File {
    QString path;
    QList<Parse> parses;
};

// Preserve first occurrence order. At most 16 items, with one source and one
// tree live at a time, including when a shared header needs both grammars.
QList<File> group(const QJsonArray& items)
{
    QList<File> files;
    for (qsizetype i = 0; i < items.size(); ++i) {
        const auto item = items.at(i).toObject();
        const auto path = item.value("file").toString();
        const auto language = item.value("language").toString();
        auto file = std::find_if(files.begin(), files.end(), [&](const File& f) { return f.path == path; });
        if (file == files.end()) {
            files.append(File { path, { { language, { i } } } });
            continue;
        }
        auto& parses = file->parses;
        auto parse = std::find_if(parses.begin(), parses.end(), [&](const Parse& p) { return p.language == language; });
        if (parse == parses.end()) {
            parses.append(Parse { language, { i } });
        } else {
            parse->positions.append(i);
        }
    }
    return files;
}

class Results {
public:
    explicit Results(qsizetype count) :
            rows(count)
    {
    }

    bool exhausted() const
    {
        return remaining == 0;
    }

    void fail(const Parse& parse, const QString& message)
    {
        partial = true;
        for (auto pos : parse.positions) {
            rows[pos] = { { "status", "failed" }, { "message", message }, { "absenceSupported", false } };
        }
    }

    void source(const Parse& parse, const QList<QJsonObject>& values)
    {
        // Syntax errors belong to the shared tree even if the first row cannot fit.
        const bool syntax = values.constFirst().value("hasSyntaxErrors").toBool();
        hasSyntaxErrors |= syntax;
        partial |= syntax;
        for (qsizetype i = 0; i < values.size(); ++i) {
            const auto& row = values.at(i);
            const auto bytes = QJsonDocument(row).toJson(QJsonDocument::Compact).size();
            if (bytes > remaining) {
                remaining = 0;
                break;
            }
            remaining -= bytes;
            const auto status = row.value("status");
            partial |= status != "complete" && status != "clipped";
            clipped |= row.value("clipped").toBool();
            for (const auto limit : row.value("limitsReached").toArray()) {
                if (!reached.contains(limit)) {
                    reached.append(limit);
                }
            }
            rows[parse.positions.at(i)] = row;
        }
    }

    void outline(const Parse& parse, const QJsonObject& data)
    {
        const auto source = data.value("entries").toArray();
        const bool syntax = data.value("hasSyntaxErrors").toBool();
        const bool incomplete = syntax || data.value("incomplete").toBool();
        hasSyntaxErrors |= syntax;
        partial |= incomplete;
        for (auto pos : parse.positions) {
            if (exhausted()) {
                break;
            }
            QJsonArray entries;
            auto limits = data.value("limitsReached").toArray();
            // Reuse the extractor's accounting. Only the final partial list needs a prefix cut.
            const auto bytes = data.value("entryBytes").toInteger();
            if (bytes <= remaining) {
                entries = source;
                remaining -= bytes;
            } else {
                for (const auto entry : source) {
                    if (!SingleFile::appendEntry(entries, entry.toObject(), remaining)) {
                        remaining = 0;
                        if (!limits.contains("outputBytes")) {
                            limits.append("outputBytes");
                        }
                        break;
                    }
                }
            }
            const bool shortened = data.value("truncated").toBool() || entries.size() < source.size();
            clipped |= shortened;
            for (const auto limit : std::as_const(limits)) {
                if (!reached.contains(limit)) {
                    reached.append(limit);
                }
            }
            const auto status = SearchResult::statusFor(incomplete, shortened, entries.isEmpty());
            rows[pos] = { { "status", status },
                          { "absenceSupported", status == "empty" },
                          { "entries", entries },
                          { "clipped", shortened },
                          { "hasSyntaxErrors", syntax },
                          { "limitsReached", limits },
                          { "message", data.value("issue") } };
        }
    }

    QJsonObject finish(const QJsonArray& items, const QJsonObject& scanned)
    {
        QJsonArray results;
        bool empty = true;
        for (qsizetype pos = 0; pos < rows.size(); ++pos) {
            auto& row = rows[pos];
            if (row.isEmpty()) {
                row = { { "status", "skipped" },
                        { "absenceSupported", false },
                        { "clipped", true },
                        { "limitsReached", QJsonArray { "outputBytes" } } };
                clipped = true;
                if (!reached.contains("outputBytes")) {
                    reached.append("outputBytes");
                }
            }
            empty &= row.value("absenceSupported").toBool();
            row.insert("id", items.at(pos).toObject().value("id"));
            results.append(row);
        }
        return { { "evidence", QJsonObject { { "results", results } } },
                 { "scope", scanned },
                 { "limitsReached", reached },
                 { "hasSyntaxErrors", hasSyntaxErrors },
                 { "incomplete", partial },
                 { "truncated", clipped },
                 { "empty", empty } };
    }

private:
    QList<QJsonObject> rows;
    // Leave space for IDs, paths, per-item diagnostics, plan and the MCP text copy.
    qsizetype remaining = 192 * 1024;
    QJsonArray reached;
    bool partial = false;
    bool clipped = false;
    bool hasSyntaxErrors = false;
};

} // namespace

QJsonObject execute(const QJsonObject& plan, const Workspace& workspace, const SearchStop& stop)
{
    const auto items = plan.value("items").toArray();
    Results results(items.size());
    QJsonArray scanned;
    int reads = 0;
    int builds = 0;
    for (const auto& file : group(items)) {
        if (results.exhausted() || stop.requested()) {
            break;
        }
        const auto read = readWorkspaceFile(workspace, file.path, [&] { return stop.requested(); });
        const auto* bytes = std::get_if<QByteArray>(&read);
        if (!bytes) {
            const auto* error = std::get_if<QString>(&read);
            for (const auto& parse : file.parses) {
                results.fail(parse, error ? *error : QStringLiteral("Expected UTF-8 source"));
            }
            continue;
        }
        ++reads;
        bool recorded = false;
        for (const auto& parse : file.parses) {
            if (results.exhausted() || stop.requested()) {
                break;
            }
            const auto* grammar = LanguageRegistry::getLanguage(parse.language);
            const auto [tree, error] = parseTree(*bytes, grammar->language, stop);
            if (!tree) {
                results.fail(parse, error);
                continue;
            }
            ++builds;
            if (!recorded) {
                scanned.append(file.path);
                recorded = true;
            }
            if (plan.value("operation") == "source") {
                QList<QJsonObject> selectors;
                for (auto pos : parse.positions) {
                    selectors.append(items.at(pos).toObject());
                }
                results.source(
                    parse,
                    declarationSources(
                        ts_tree_root_node(tree.get()),
                        *bytes,
                        selectors,
                        plan.value("maxTextBytes").toInt(),
                        stop));
                continue;
            }
            auto options = plan;
            options.insert("language", parse.language);
            results.outline(parse, fileSkeleton(ts_tree_root_node(tree.get()), *bytes, options, stop));
        }
    }
    return results.finish(
        items,
        { { "files", scanned }, { "filesTruncated", false }, { "filesRead", reads }, { "treeBuilds", builds } });
}

} // namespace treemcp::FileGroup
