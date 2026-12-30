#include "Definitions.hpp"

#include "DefinitionQueries.hpp"
#include "Documentation.hpp"
#include "FileSkeleton.hpp"
#include "Matches.hpp"
#include "ScanMetadata.hpp"
#include "SearchResult.hpp"
#include "SingleFile.hpp"

#include <algorithm>

namespace treemcp::Definitions {

namespace {

QString qualifiedPrefix(const QJsonObject& plan)
{
    const auto owner = plan.value("owner").toString();
    if (owner.isEmpty()) {
        return {};
    }
    const auto language = plan.value("language").toString();
    return owner + (language == "cpp" || language == "c" || language == "rust" ? "::" : ".");
}

} // namespace

bool accepts(const QString& kind, const Declaration& decl)
{
    if (decl.kind == "function" && ts_node_is_null(decl.body)) {
        return false;
    }
    if (kind == "method") {
        return decl.kind == "function" && decl.member;
    }
    if (kind == "type") {
        return decl.kind == "type" || decl.kind == "struct" || decl.kind == "union" || decl.kind == "enum" ||
            decl.kind == "alias" || decl.kind == "interface" || decl.kind == "trait" || decl.kind == "opaque";
    }
    if (kind == "variable") {
        return decl.kind == "variable" || decl.kind == "field";
    }
    return kind == decl.kind;
}

Search::Search(const QJsonObject& plan, const LanguageDefinition& grammar, const SearchStop& observer) :
        options(plan),
        stop(observer),
        filter(plan.value("name").toString()),
        ownerPrefix(qualifiedPrefix(plan)),
        qualified(plan.value("qualifiedName").toString()),
        prefix(plan.value("prefix").toString()),
        literal(filter.toUtf8()),
        beginning(prefix.toUtf8()),
        details(plan.value("details").toBool()),
        explicitRanges(plan.value("explicitRanges").toBool()),
        maxMatches(plan.value("maxMatches").toInt())
{
    const bool needDeclaration = details || explicitRanges || !ownerPrefix.isEmpty() || !qualified.isEmpty() ||
        plan.value("documentation").toBool();
    for (const auto kind : plan.value("kinds").toArray()) {
        auto& item = items.emplace_back();
        item.kind = kind.toString();
        item.query = DefinitionQueries::lookup(grammar, item.kind, needDeclaration, stop, item.error);
    }
}

void Search::limit(Item& item, const QString& key, bool full)
{
    item.clipped = true;
    item.full |= full;
    if (!reached.contains(key)) {
        reached.append(key);
    }
}

void Search::add(Item& item, const QString& path, const TSRange& range, const QString& name, QJsonObject extra)
{
    if (item.names.size() == maxMatches) {
        limit(item, "maxMatches");
        return;
    }
    extra.insert("name", name);
    extra.insert("path", path);
    extra.insert(explicitRanges ? "nameRange" : "range", nodeRange(range));
    if (!SingleFile::appendEntry(item.names, extra, remaining)) {
        limit(item, "outputBytes");
    }
}

bool Search::finished() const
{
    return std::all_of(items.begin(), items.end(), [](const Item& item) { return item.full || !item.error.isEmpty(); });
}

QString Search::collect(TSNode root, const QByteArray& source, const QString& path)
{
    QString issue;
    const bool syntaxErrors = ts_node_has_error(root);
    Documentation documentation(options);
    const auto active = [](const Item& item) { return item.error.isEmpty() && !item.full; };
    const auto declaration = [&](const Item& item) { return active(item) && !item.query; };
    if (std::any_of(items.begin(), items.end(), declaration)) {
        const auto wanted = [&](const Declaration& decl) {
            if (!ownerPrefix.isEmpty() &&
                (decl.localOffset() != ownerPrefix.size() || !decl.qualified.startsWith(ownerPrefix)))
            {
                return false;
            }
            return (filter.isEmpty() || filter == decl.name) && (prefix.isEmpty() || decl.name.startsWith(prefix)) &&
                (qualified.isEmpty() || qualified == decl.qualified) &&
                std::any_of(items.begin(), items.end(), [&](const Item& item) {
                       return declaration(item) && accepts(item.kind, decl);
                   });
        };
        issue = visitDeclarations(
            root,
            source,
            options,
            stop,
            [&](const Declaration& decl) {
                for (auto& item : items) {
                    if (!declaration(item) || !accepts(item.kind, decl)) {
                        continue;
                    }
                    QJsonObject extra;
                    if (!documentation.include(
                            extra,
                            decl.node,
                            decl.body,
                            source,
                            stop,
                            syntaxErrors,
                            item.kind != "import" && item.kind != "variable"))
                    {
                        continue;
                    }
                    if (extra.value("documentation").toObject().value("summaryTruncated").toBool()) {
                        limit(item, "maxDocBytes", false);
                    }
                    if (details || explicitRanges) {
                        extra.insert("declarationRange", nodeRange(decl.range));
                    }
                    if (details || !ownerPrefix.isEmpty() || !qualified.isEmpty()) {
                        extra.insert("qualifiedName", decl.qualified);
                    }
                    if (details) {
                        extra.insert("signature", QString::fromUtf8(decl.signature));
                        extra.insert("signatureTruncated", decl.clipped);
                        if (decl.clipped) {
                            limit(item, "maxSignatureBytes", false);
                        }
                    }
                    add(item, path, decl.identifier, decl.name, extra);
                }
                return std::any_of(items.begin(), items.end(), declaration);
            },
            wanted);
        if (!issue.isEmpty()) {
            for (auto& item : items) {
                if (!item.query) {
                    item.partial = true;
                }
            }
        }
    }
    for (auto& item : items) {
        if (!active(item) || !item.query || stop.requested()) {
            continue;
        }
        item.error = visitMatches(
            root,
            source,
            *item.query,
            [&](const TSQueryMatch& match, bool) {
                const auto node = match.captures[0].node;
                const auto start = ts_node_start_byte(node);
                const auto size = ts_node_end_byte(node) - start;
                const auto spelling = QByteArrayView(source).sliced(start, size);
                if ((!literal.isEmpty() && spelling != literal) ||
                    (!beginning.isEmpty() && !spelling.startsWith(beginning)))
                {
                    return true;
                }
                const auto hit = copyMatch(match, item.query->query.get(), source, path, {});
                QJsonObject extra;
                documentation.include(extra, node, {}, source, stop, syntaxErrors, false);
                if (hit.clipped()) {
                    extra.insert("nameTruncated", true);
                    limit(item, "nameBytes", false);
                }
                add(item, path, sourceRange(node), QString::fromUtf8(hit.captures.front().text), extra);
                return !item.full;
            },
            item.partial,
            stop,
            &cursor);
    }
    return issue;
}

QJsonObject Search::finish(ScanMetadata& metadata) const
{
    const bool partial = metadata.incomplete;
    QJsonArray groups;
    bool empty = true;
    for (const auto& key : reached) {
        metadata.clip(key);
    }
    for (const auto& item : items) {
        auto status = SearchResult::statusFor(partial || item.partial, item.clipped, item.names.isEmpty());
        QJsonObject entry { { "kind", item.kind }, { "matches", item.names } };
        if (!item.error.isEmpty()) {
            status = "failed";
            entry.insert("error", item.error);
        }
        entry.insert("status", status);
        entry.insert("absenceSupported", status == "empty");
        groups.append(entry);
        metadata.incomplete |= item.partial || !item.error.isEmpty();
        empty &= item.names.isEmpty();
    }
    return metadata.finish({ { "items", groups }, { "empty", empty } });
}

} // namespace treemcp::Definitions
