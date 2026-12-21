#include "Definitions.hpp"

#include "FileSkeleton.hpp"
#include "GrammarRules.hpp"
#include "Matches.hpp"
#include "SingleFile.hpp"

#include <algorithm>
#include <map>
#include <mutex>

namespace treemcp::Definitions {

// Each query captures one spelling. Other kinds share the streaming
// declaration extractor so scopes and headers agree with outline and calls.
QString pattern(const QString& language, const QString& kind, bool details)
{
    if (GrammarRules::handles(language)) {
        return {};
    }
    if (language == "python") {
        if (kind == "type") {
            return "(type_alias_statement left: (type (identifier) @name))";
        }
        if (kind == "variable") {
            return "(assignment left: (identifier) @name)";
        }
        if (kind == "import") {
            return "(import_statement name: (dotted_name) @name) "
                   "(import_from_statement name: (dotted_name) @name) "
                   "(future_import_statement name: (dotted_name) @name) "
                   "(aliased_import alias: (identifier) @name)";
        }
        if (!details && kind == "function") {
            return "(function_definition name: (identifier) @name)";
        }
        if (!details && kind == "class") {
            return "(class_definition name: (identifier) @name)";
        }
    } else if (kind == "import") {
        if (language == "cpp" || language == "c") {
            return "(preproc_include path: (_) @name)";
        }
        if (language == "go") {
            return "(import_spec path: (_) @name)";
        }
        if (language == "rust") {
            return "(use_declaration argument: (_) @name)";
        }
        if (language == "java") {
            return "(import_declaration [(identifier) (scoped_identifier)] @name)";
        }
        return "(import_statement source: (string) @name)";
    } else if (kind == "variable") {
        if (language == "go") {
            // Only the first const name has a field in this grammar. Values
            // are nested in expression_list, outside the direct children.
            return "(var_spec name: (identifier) @name) (const_spec (identifier) @name) "
                   "(short_var_declaration left: (expression_list (identifier) @name))";
        }
        if (language == "rust") {
            return "(let_declaration pattern: (identifier) @name) (const_item name: (identifier) @name) "
                   "(static_item name: (identifier) @name)";
        }
        if (language != "cpp" && language != "c") {
            return "(variable_declarator name: (identifier) @name)";
        }
    }
    return {};
}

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

namespace {

// The key space is limited to the bundled grammars and fixed strings from
// pattern(). No client query, filter, capture or cursor enters this table.
const CompiledQuery*
    builtinQuery(const TSLanguage* grammar, const QString& source, const SearchStop& stop, QString& error)
{
    static std::mutex mutex;
    static std::map<const TSLanguage*, std::map<QString, CompiledQuery>> templates;
    {
        std::lock_guard lock(mutex);
        const auto& queries = templates[grammar];
        const auto found = queries.find(source);
        if (found != queries.end()) {
            return &found->second;
        }
    }

    // Compile outside the lock. Concurrent first users may race to publish
    // the same immutable query. Map insertions preserve existing addresses.
    CompiledQuery query;
    const auto result = query.compile(grammar, source, stop);
    if (const auto* diagnostic = std::get_if<QueryDiagnostic>(&result)) {
        error = diagnostic->message;
        return nullptr;
    }
    if (std::get<QueryStatus>(result) == QueryStatus::Interrupted) {
        return nullptr;
    }
    std::lock_guard lock(mutex);
    return &templates[grammar].try_emplace(source, std::move(query)).first->second;
}

} // namespace

Search::Search(const QJsonObject& plan, const TSLanguage* grammar, const SearchStop& observer) :
        options(plan),
        stop(observer),
        filter(plan.value("name").toString()),
        owner(plan.value("owner").toString()),
        qualified(plan.value("qualifiedName").toString()),
        prefix(plan.value("prefix").toString()),
        documentation(plan),
        details(plan.value("details").toBool()),
        explicitRanges(plan.value("explicitRanges").toBool()),
        maxMatches(plan.value("maxMatches").toInt())
{
    const auto language = plan.value("language").toString();
    for (const auto kind : plan.value("kinds").toArray()) {
        auto& item = items.emplace_back();
        item.kind = kind.toString();
        const auto source = pattern(
            language,
            item.kind,
            details || explicitRanges || !owner.isEmpty() || !qualified.isEmpty() ||
                plan.value("documentation").toBool());
        if (!source.isEmpty()) {
            item.query = builtinQuery(grammar, source, stop, item.error);
        }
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
    const auto language = options.value("language").toString();
    const auto separator = language == "cpp" || language == "c" || language == "rust" ? "::" : ".";
    const auto ownerPrefix = owner.isEmpty() ? QString() : owner + separator;
    const auto active = [](const Item& item) { return item.error.isEmpty() && !item.full; };
    const auto declaration = [&](const Item& item) { return active(item) && !item.query; };
    if (std::any_of(items.begin(), items.end(), declaration)) {
        const auto wanted = [&](const Declaration& decl) {
            if (!ownerPrefix.isEmpty() &&
                (decl.qualified.size() != ownerPrefix.size() + decl.name.size() ||
                 !decl.qualified.startsWith(ownerPrefix)))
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
                    if (details || !owner.isEmpty() || !qualified.isEmpty()) {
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
    const auto literal = filter.toUtf8();
    const auto beginning = prefix.toUtf8();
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
            stop);
    }
    return issue;
}
} // namespace treemcp::Definitions
