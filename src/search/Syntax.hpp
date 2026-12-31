#ifndef TREEMCP_SYNTAX_HPP
#define TREEMCP_SYNTAX_HPP

#include "SearchStop.hpp"

#include <QScopeGuard>
#include <tree_sitter/api.h>

#include <string_view>

namespace treemcp::Syntax {
inline std::string_view typeOf(TSNode node)
{
    return ts_node_is_null(node) ? "" : ts_node_type(node);
}

inline bool isComment(std::string_view type)
{
    return type == "comment" || type == "line_comment" || type == "block_comment" || type == "html_comment" ||
        type == "multiline_comment" || type == "documentation_comment" || type == "haddock";
}

inline bool scriptFunctionValue(std::string_view type)
{
    return type == "arrow_function" || type == "function_expression" || type == "generator_function";
}

inline bool callable(std::string_view type)
{
    return type == "function_definition" || type == "function_declaration" ||
        type == "generator_function_declaration" || type == "function_item" || type == "method_definition" ||
        type == "method_declaration" || type == "constructor_declaration" ||
        type == "compact_constructor_declaration" || type == "lambda" || type == "lambda_expression" ||
        scriptFunctionValue(type) || type == "func_literal" || type == "closure_expression";
}

inline TSNode field(TSNode node, std::string_view key)
{
    if (ts_node_is_null(node)) {
        return {};
    }
    return ts_node_child_by_field_name(node, key.data(), static_cast<uint32_t>(key.size()));
}

inline constexpr int MAX_WALK_DEPTH = 256;
enum class WalkStep {
    Descend,
    Skip,
    Stop
};

inline std::string_view currentField(const TSTreeCursor& cursor)
{
    const char* key = ts_tree_cursor_current_field_name(&cursor);
    return key ? key : "";
}

// Preorder including anonymous missing tokens. An intentional stop preserves
// any earlier depth overflow. Only look up the field when a visitor needs it.
template<class Visitor>
bool walkCursor(TSNode root, const SearchStop& stop, const Visitor& visit)
{
    auto cursor = ts_tree_cursor_new(root);
    const auto guard = qScopeGuard([&cursor] { ts_tree_cursor_delete(&cursor); });
    int depth = 0;
    bool complete = true;
    while (!stop.requested()) {
        const auto node = ts_tree_cursor_current_node(&cursor);
        const auto step = visit(node, depth, cursor);
        if (step == WalkStep::Stop) {
            return complete;
        }
        if (step == WalkStep::Descend && ts_node_child_count(node) > 0) {
            if (depth == MAX_WALK_DEPTH) {
                complete = false;
            } else if (ts_tree_cursor_goto_first_child(&cursor)) {
                ++depth;
                continue;
            }
        }
        while (depth && !ts_tree_cursor_goto_next_sibling(&cursor)) {
            ts_tree_cursor_goto_parent(&cursor);
            --depth;
        }
        if (!depth) {
            return complete;
        }
    }
    return false;
}

template<class Visitor>
bool walk(TSNode root, const SearchStop& stop, const Visitor& visit)
{
    return walkCursor(root, stop, [&](TSNode node, int depth, const TSTreeCursor&) {
        return visit(node, depth) ? WalkStep::Descend : WalkStep::Skip;
    });
}

// A cursor keeps walks over wide modules and parameter lists linear.
template<class Visitor>
void children(TSNode node, const Visitor& visit)
{
    if (ts_node_is_null(node)) {
        return;
    }
    TSTreeCursor cursor = ts_tree_cursor_new(node);
    const auto guard = qScopeGuard([&cursor] { ts_tree_cursor_delete(&cursor); });
    if (ts_tree_cursor_goto_first_child(&cursor)) {
        do {
            if (!visit(ts_tree_cursor_current_node(&cursor), currentField(cursor))) {
                break;
            }
        } while (ts_tree_cursor_goto_next_sibling(&cursor));
    }
}

inline TSNode token(TSNode node, std::string_view type)
{
    TSNode result {};
    children(node, [&](TSNode child, std::string_view) {
        if (typeOf(child) == type) {
            result = child;
            return false;
        }
        return true;
    });
    return result;
}

inline bool hasToken(TSNode node, std::string_view type)
{
    return !ts_node_is_null(token(node, type));
}

// Comments can occupy any named child position, including the first.
inline TSNode namedChild(TSNode node, int position, std::string_view type = {})
{
    TSNode result {};
    children(node, [&](TSNode child, std::string_view) {
        if (ts_node_is_named(child) && !ts_node_is_extra(child) && !isComment(typeOf(child)) &&
            (type.empty() || typeOf(child) == type) && position-- == 0)
        {
            result = child;
            return false;
        }
        return true;
    });
    return result;
}

inline TSNode firstNamed(TSNode node, std::string_view type = {})
{
    return namedChild(node, 0, type);
}

inline bool scriptWrapper(std::string_view type)
{
    return type == "parenthesized_expression" || type == "as_expression" || type == "satisfies_expression" ||
        type == "non_null_expression";
}

inline TSNode scriptValue(TSNode node)
{
    for (int i = 0; i < MAX_WALK_DEPTH && scriptWrapper(typeOf(node)); ++i) {
        node = firstNamed(node);
    }
    return node;
}

} // namespace treemcp::Syntax
#endif // TREEMCP_SYNTAX_HPP
