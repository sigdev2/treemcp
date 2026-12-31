#include "References.hpp"

#include "FileSkeleton.hpp"
#include "Matches.hpp"
#include "ScanMetadata.hpp"
#include "SingleFile.hpp"
#include "Syntax.hpp"

#include <algorithm>
#include <span>
#include <vector>

namespace treemcp {
namespace {
using namespace Syntax;

struct Ancestor {
    TSNode node;
    bool imported;
    bool pattern;
};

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

bool binding(TSNode parent, TSNode outer, TSNode node, std::string_view key)
{
    const auto type = typeOf(parent);
    if ((type == "arrow_function" && key == "parameter") ||
        (key == "pattern" && (type == "parameter" || type == "required_parameter" || type == "optional_parameter")))
    {
        return true;
    }
    if (type == "list_splat_pattern" || type == "dictionary_splat_pattern" || type == "rest_pattern") {
        const auto owner = typeOf(outer);
        return owner == "parameters" || owner == "lambda_parameters" || owner == "typed_parameter" ||
            owner == "formal_parameters" || owner == "required_parameter" || owner == "array_pattern" ||
            owner == "object_pattern";
    }
    if (type == "type" || type == "expression_list") {
        if (typeOf(outer) == "type_switch_statement" && ts_node_eq(parent, field(outer, "alias"))) {
            return true;
        }
        if ((typeOf(outer) == "type_alias_statement" || typeOf(outer) == "short_var_declaration" ||
             ((typeOf(outer) == "range_clause" || typeOf(outer) == "receive_statement") && hasToken(outer, ":="))) &&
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
         type == "bind" || type == "signature" || type == "resource" || type == "instanceof_expression" ||
         type == "named_expression"))
    {
        return true;
    }
    return key == "declarator" || key == "bound_identifier" ||
        (key == "left" &&
         (type == "assignment" || type == "short_var_declaration" || type == "assignment_pattern" ||
          type == "object_assignment_pattern" || type == "for_statement" || type == "for_in_clause" ||
          type == "foreach_statement")) ||
        (type == "pair_pattern" && key == "value") || type == "array_pattern" ||
        (type == "as_pattern_target" && typeOf(outer) == "as_pattern") ||
        (key == "pattern" && (type == "let_declaration" || (type == "alternative" && typeOf(node) == "variable"))) ||
        type == "parameters" || type == "formal_parameters" || type == "method_parameters" || type == "patterns" ||
        type == "lambda_parameters" || type == "typed_parameter" ||
        typeOf(node) == "shorthand_property_identifier_pattern";
}

bool invocation(std::string_view type)
{
    return type == "call" || type == "call_expression" || type == "apply" || type == "function_call_expression" ||
        type == "invocation_expression" || type == "method_invocation" || type == "member_call_expression" ||
        type == "scoped_call_expression" || type == "nullsafe_member_call_expression" || type == "builtin_function";
}

// Follow only the selected member through a call target. Object names and
// arguments in the same expression are independent spelling matches.
QString role(TSNode node, std::span<const Ancestor> ancestors, std::string_view key)
{
    if (ancestors.back().imported) {
        return QStringLiteral("import");
    }
    if (ancestors.back().pattern) {
        return typeOf(node) == "variable" ? QStringLiteral("definition") : QStringLiteral("value");
    }
    const auto outer = ancestors.size() < 2 ? TSNode {} : ancestors[ancestors.size() - 2].node;
    if (binding(ancestors.back().node, outer, node, key)) {
        return QStringLiteral("definition");
    }
    bool member = false;
    for (auto it = ancestors.rbegin(); it != ancestors.rend(); ++it) {
        const auto parent = it->node;
        const auto type = typeOf(parent);
        if (type == "infix") {
            const auto next = it + 1;
            if (next != ancestors.rend() && typeOf(next->node) == "function") {
                return QStringLiteral("definition");
            }
            if (ts_node_eq(node, field(parent, "operator"))) {
                return QStringLiteral("call");
            }
            break;
        }
        if (type == "prefix_id" && (typeOf(outer) == "function" || typeOf(outer) == "signature")) {
            return QStringLiteral("definition");
        }
        if (invocation(type)) {
            auto target = field(parent, "function");
            if (type == "apply" && ts_node_is_null(target)) {
                break;
            }
            if (ts_node_is_null(target)) {
                target = field(parent, type == "call" ? "method" : "name");
            }
            if (ts_node_is_null(target)) {
                target = firstNamed(parent);
            }
            if (ts_node_eq(node, target)) {
                if (phpCallableReference(parent)) {
                    return type == "function_call_expression" ? QStringLiteral("value") : QStringLiteral("member");
                }
                return QStringLiteral("call");
            }
            break;
        }
        if (type == "parenthesized_expression" || type == "navigation_suffix" || type == "generic_name" ||
            type == "prefix_id" || type == "infix_id" || type == "parens" ||
            (type == "tuple_expression" && ts_node_is_null(namedChild(parent, 1)) && !hasToken(parent, ",")) ||
            type == "template_function" || type == "template_method" ||
            (type == "generic_function" && ts_node_eq(node, field(parent, "function"))))
        {
            node = parent;
            continue;
        }
        if (type != "attribute" && type != "member_expression" && type != "field_expression" &&
            type != "member_access_expression" && type != "nullsafe_member_access_expression" &&
            type != "selector_expression" && type != "navigation_expression" && type != "field_access" &&
            type != "qualified_identifier" && type != "scoped_identifier" && type != "qualified_name" &&
            type != "relative_name" && type != "qualified")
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
    const auto language = plan.value("language");
    const bool haskell = language == "haskell";
    const bool ruby = language == "ruby";
    Ancestor ancestors[MAX_WALK_DEPTH + 1];
    const bool complete = walkCursor(root, stop, [&](TSNode node, int depth, const TSTreeCursor& cursor) {
        const auto kind = typeOf(node);
        if (depth && (!ts_node_is_named(node) || isComment(kind))) {
            return WalkStep::Skip;
        }
        const bool imported = depth && ancestors[depth - 1].imported;
        const bool hasChildren = ts_node_named_child_count(node) > 0;
        const bool composite = kind == "variable_name" || (ruby && kind == "setter");
        if (!depth || (!composite && (hasChildren || (!identifier(kind) && !(haskell && kind == "operator"))))) {
            const bool pattern = haskell && depth &&
                (ancestors[depth - 1].pattern || kind == "patterns" ||
                 (typeOf(ancestors[depth - 1].node) == "alternative" && currentField(cursor) == "pattern"));
            ancestors[depth] = { node, imported || importNode(kind), pattern };
            return hasChildren ? WalkStep::Descend : WalkStep::Skip;
        }
        const auto start = ts_node_start_byte(node);
        if (QByteArrayView(source).sliced(start, ts_node_end_byte(node) - start) != name) {
            return WalkStep::Skip;
        }
        if (matches.size() + static_cast<qsizetype>(hits.size()) == maxMatches) {
            limit = QStringLiteral("maxMatches");
            return WalkStep::Stop;
        }
        const std::span<const Ancestor> parents(ancestors, static_cast<std::size_t>(depth));
        hits.push_back({ sourceRange(node), role(node, parents, currentField(cursor)), {} });
        return WalkStep::Skip;
    });
    const auto issue = complete || stop.requested() ? QString() : QStringLiteral("Reference depth limit reached");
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
            if (decl.kind != "impl" && decl.kind != "test" && hit->range.start_byte == decl.identifier.start_byte &&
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

QJsonObject References::finish(ScanMetadata& metadata) const
{
    if (finished()) {
        metadata.clip(limit);
    }
    return metadata.finish(
        { { "evidence", QJsonObject { { "references", matches } } }, { "empty", matches.isEmpty() } });
}
} // namespace treemcp
