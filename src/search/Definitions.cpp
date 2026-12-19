#include "Definitions.hpp"

#include "FileSkeleton.hpp"
#include "Matches.hpp"
#include "SingleFile.hpp"

#include <algorithm>

namespace treemcp::Definitions {
namespace {

// Each query captures one spelling. Other kinds share the streaming
// declaration extractor so scopes and headers agree with outline and calls.
QString pattern(const QString& language, const QString& kind, bool details)
{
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
            decl.kind == "alias" || decl.kind == "interface" || decl.kind == "trait";
    }
    if (kind == "variable") {
        return decl.kind == "variable" || decl.kind == "field";
    }
    return kind == decl.kind;
}

} // namespace

QJsonArray kinds(const QString& language)
{
    QJsonArray result;
    if (language != "c" && language != "rust" && language != "go") {
        result.append("class");
    }
    result.append("function");
    if (language != "c") {
        result.append("method");
    }
    if (language != "javascript") {
        result.append("type");
    }
    result.append("variable");
    result.append("import");
    return result;
}

Search::Search(const QJsonObject& plan, const TSLanguage* grammar, const SearchStop& observer) :
        options(plan),
        stop(observer),
        filter(plan.value("name").toString()),
        details(plan.value("details").toBool()),
        maxMatches(plan.value("maxMatches").toInt())
{
    const auto language = plan.value("language").toString();
    for (const auto kind : plan.value("kinds").toArray()) {
        auto& item = items.emplace_back();
        item.kind = kind.toString();
        const auto source = pattern(language, item.kind, details);
        if (!source.isEmpty()) {
            const auto compiled = item.query.compile(grammar, source, stop);
            if (const auto* error = std::get_if<QueryDiagnostic>(&compiled)) {
                item.error = error->message;
            }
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
    extra.insert("range", nodeRange(range));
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
    const auto active = [](const Item& item) { return item.error.isEmpty() && !item.full; };
    const auto declaration = [&](const Item& item) { return active(item) && !item.query.query; };
    if (std::any_of(items.begin(), items.end(), declaration)) {
        const auto wanted = [&](const Declaration& decl) {
            return (filter.isEmpty() || filter == decl.name) &&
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
                    if (details) {
                        extra.insert("qualifiedName", decl.qualified);
                        extra.insert("declarationRange", nodeRange(decl.range));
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
                if (!item.query.query) {
                    item.partial = true;
                }
            }
        }
    }
    const auto literal = filter.toUtf8();
    for (auto& item : items) {
        if (!active(item) || !item.query.query || stop.requested()) {
            continue;
        }
        item.error = visitMatches(
            root,
            source,
            item.query,
            [&](const TSQueryMatch& match, bool) {
                const auto node = match.captures[0].node;
                const auto start = ts_node_start_byte(node);
                const auto size = ts_node_end_byte(node) - start;
                if (!literal.isEmpty() && QByteArrayView(source).sliced(start, size) != literal) {
                    return true;
                }
                const auto hit = copyMatch(match, item.query.query.get(), source, path, {});
                QJsonObject extra;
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
