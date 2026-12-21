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

// Preorder with a bounded cursor stack, including anonymous missing tokens.
// The visitor can prune a subtree (comments or a nested callable).
template<class Visitor>
bool walk(TSNode root, const SearchStop& stop, const Visitor& visit)
{
    constexpr int MAX_DEPTH = 256;
    auto cursor = ts_tree_cursor_new(root);
    const auto guard = qScopeGuard([&cursor] { ts_tree_cursor_delete(&cursor); });
    int depth = 0;
    bool complete = true;
    while (!stop.requested()) {
        const auto node = ts_tree_cursor_current_node(&cursor);
        if (visit(node, depth) && ts_node_child_count(node) > 0) {
            if (depth == MAX_DEPTH) {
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
            const char* key = ts_tree_cursor_current_field_name(&cursor);
            if (!visit(ts_tree_cursor_current_node(&cursor), std::string_view(key ? key : ""))) {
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

} // namespace treemcp::Syntax
#endif // TREEMCP_SYNTAX_HPP
