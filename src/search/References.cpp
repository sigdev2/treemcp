#include "References.hpp"

#include "FileSkeleton.hpp"
#include "Matches.hpp"
#include "SingleFile.hpp"
#include "Syntax.hpp"

#include <algorithm>
#include <vector>

namespace treemcp {
namespace {
using namespace Syntax;

struct Occurrence {
    TSRange range;
    QString role;
    QString enclosing;
};

bool identifier(std::string_view type)
{
    return type == "identifier" || type == "simple_identifier" || type == "type_identifier" ||
        type == "field_identifier" || type == "property_identifier" || type == "namespace_identifier" ||
        type == "package_identifier" || type == "shorthand_property_identifier" ||
        type == "shorthand_property_identifier_pattern" || type == "shorthand_field_identifier" ||
        type == "private_property_identifier" || type == "constant" || type == "instance_variable" ||
        type == "class_variable" || type == "global_variable" || type == "variable_name" || type == "name" ||
        type == "variable" || type == "constructor" || type == "module_id" || type == "builtin_identifier";
}

bool importNode(std::string_view type)
{
    return type == "import" || type == "import_statement" || type == "import_from_statement" ||
        type == "future_import_statement" || type == "import_declaration" || type == "use_declaration" ||
        type == "namespace_use_declaration" || type == "using_directive" || type == "preproc_include";
}

bool binding(TSNode parent, TSNode node, std::string_view key)
{
    const auto type = typeOf(parent);
    if ((type == "arrow_function" && key == "parameter") ||
        (key == "pattern" && (type == "parameter" || type == "required_parameter" || type == "optional_parameter")))
    {
        return true;
    }
    if (type == "list_splat_pattern" || type == "dictionary_splat_pattern" || type == "rest_pattern") {
        const auto owner = typeOf(ts_node_parent(parent));
        return owner == "parameters" || owner == "lambda_parameters" || owner == "typed_parameter" ||
            owner == "formal_parameters" || owner == "required_parameter";
    }
    if (type == "type" || type == "expression_list") {
        const auto outer = ts_node_parent(parent);
        if ((typeOf(outer) == "type_alias_statement" || typeOf(outer) == "short_var_declaration") &&
            ts_node_eq(parent, field(outer, "left")))
        {
            return true;
        }
    }
    if (type == "variable_declaration" || type == "class_parameter" || type == "parameter" ||
        type == "property_element")
    {
        return key == "name" || (key.empty() && ts_node_eq(firstNamed(parent), node));
    }
    if (type == "assignment_expression" && typeOf(node) == "variable_name" && key == "left") {
        return true;
    }
    if (key == "name" &&
        (type.ends_with("_declaration") || type.ends_with("_definition") || type.ends_with("_declarator") ||
         type.ends_with("_parameter") || type.ends_with("_spec") || type.ends_with("_item") || type == "function" ||
         type == "bind" || type == "signature"))
    {
        return true;
    }
    return key == "declarator" || key == "bound_identifier" ||
        (key == "left" && (type == "assignment" || type == "short_var_declaration" || type == "assignment_pattern")) ||
        (key == "pattern" && type == "let_declaration") || type == "parameters" || type == "formal_parameters" ||
        type == "method_parameters" || type == "patterns" || type == "lambda_parameters" || type == "typed_parameter" ||
        type == "shorthand_property_identifier_pattern";
}

bool invocation(std::string_view type)
{
    return type == "call" || type == "call_expression" || type == "apply" || type == "function_call_expression" ||
        type == "invocation_expression" || type == "method_invocation" || type == "member_call_expression" ||
        type == "scoped_call_expression" || type == "nullsafe_member_call_expression" || type == "builtin_function";
}

// Follow only the selected member through a call target. Object names and
// arguments in the same expression are independent spelling matches.
QString role(TSNode node, bool imported)
{
    if (imported) {
        return QStringLiteral("import");
    }
    bool member = false;
    for (int depth = 0; depth < 256; ++depth) {
        const auto parent = ts_node_parent(node);
        const auto type = typeOf(parent);
        if (invocation(type)) {
            auto target = field(parent, "function");
            if (ts_node_is_null(target)) {
                target = field(parent, type == "call" ? "method" : "name");
            }
            if (ts_node_is_null(target)) {
                target = firstNamed(parent);
            }
            if (ts_node_eq(node, target)) {
                return QStringLiteral("call");
            }
            break;
        }
        if (type == "parenthesized_expression" || type == "navigation_suffix" || type == "generic_name" ||
            type == "template_function" || type == "template_method")
        {
            node = parent;
            continue;
        }
        if (type != "attribute" && type != "member_expression" && type != "field_expression" &&
            type != "member_access_expression" && type != "nullsafe_member_access_expression" &&
            type != "selector_expression" && type != "navigation_expression" && type != "field_access" &&
            type != "qualified_identifier" && type != "scoped_identifier" && type != "qualified_name" &&
            type != "qualified")
        {
            break;
        }
        if (ts_node_end_byte(node) != ts_node_end_byte(parent)) {
            break;
        }
        member = true;
        node = parent;
    }
    return member ? QStringLiteral("member") : QStringLiteral("value");
}
} // namespace

References::References(const QJsonObject& options, const SearchStop& observer) :
        plan(options),
        stop(observer),
        name(options.value("name").toString().toUtf8()),
        maxMatches(options.value("maxMatches").toInt())
{
}

QString References::collect(TSNode root, const QByteArray& source, const QString& path)
{
    std::vector<Occurrence> hits;
    QString issue;
    const auto scan = [&](auto&& self, TSNode parent, int depth, bool imported) -> void {
        if (depth == 256) {
            issue = QStringLiteral("Reference depth limit reached");
            return;
        }
        const auto type = typeOf(parent);
        imported |= importNode(type);
        children(parent, [&](TSNode node, std::string_view key) {
            if (stop.requested() || finished()) {
                return false;
            }
            const auto kind = typeOf(node);
            if (!ts_node_is_named(node) || isComment(kind)) {
                return true;
            }
            if (identifier(kind) && (kind == "variable_name" || !ts_node_named_child_count(node))) {
                const auto span = sourceRange(node);
                if (QByteArrayView(source).sliced(span.start_byte, span.end_byte - span.start_byte) == name) {
                    if (matches.size() + static_cast<qsizetype>(hits.size()) == maxMatches) {
                        limit = QStringLiteral("maxMatches");
                        return false;
                    }
                    const bool definition = !imported && binding(parent, node, key);
                    hits.push_back({ span, definition ? QStringLiteral("definition") : role(node, imported), {} });
                }
            } else if (ts_node_named_child_count(node)) {
                self(self, node, depth + 1, imported);
            }
            return !finished();
        });
    };
    scan(scan, root, 0, false);
    if (hits.empty() || stop.requested()) {
        return issue;
    }

    // Annotate only the bounded matches, in place. Preorder lets inner
    // declarations supersede outer ones without building a symbol index.
    const auto problem = visitDeclarations(root, source, plan, stop, [&](const Declaration& decl) {
        auto hit = std::lower_bound(
            hits.begin(),
            hits.end(),
            decl.range.start_byte,
            [](const Occurrence& occurrence, uint32_t start) { return occurrence.range.start_byte < start; });
        for (; hit != hits.end() && hit->range.start_byte < decl.range.end_byte; ++hit) {
            if (decl.kind != "impl" && hit->range.start_byte == decl.identifier.start_byte &&
                hit->range.end_byte == decl.identifier.end_byte)
            {
                hit->role = QStringLiteral("definition");
            } else if (hit->range.end_byte <= decl.range.end_byte) {
                hit->enclosing = decl.qualified;
            }
        }
        return !stop.requested();
    });
    for (const auto& hit : hits) {
        QJsonObject entry { { "path", path },
                            { "name", plan.value("name") },
                            { "range", nodeRange(hit.range) },
                            { "role", hit.role },
                            { "resolution", "nameOnly" } };
        if (!hit.enclosing.isEmpty()) {
            entry.insert("enclosing", hit.enclosing);
        }
        if (!SingleFile::appendEntry(matches, entry, remaining)) {
            limit = QStringLiteral("outputBytes");
            break;
        }
    }
    return issue.isEmpty() ? problem : issue;
}

void References::finish(QJsonObject& data) const
{
    if (finished()) {
        auto limits = data.value("limitsReached").toArray();
        limits.append(limit);
        data.insert("limitsReached", limits);
        data.insert("truncated", true);
    }
    data.insert("evidence", QJsonObject { { "references", matches } });
    data.insert("empty", matches.isEmpty());
}
} // namespace treemcp
