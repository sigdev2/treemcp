#ifndef TREEMCP_SYNTAX_HPP
#define TREEMCP_SYNTAX_HPP

#include "SearchStop.hpp"

#include <QScopeGuard>
#include <tree_sitter/api.h>

#include <array>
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

inline bool isAttribute(std::string_view type)
{
    return type == "attribute_item" || type == "annotation" || type == "decorator";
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

// A previous-sibling lookup can rescan the whole prefix of a wide parent.
// Keep short prefixes cheap and fold longer runs in source order with a
// forward cursor. Memory stays bounded even for a file full of comments.
template<class State, class Visitor>
State leadingTrivia(TSNode node, const SearchStop& stop, const Visitor& visit)
{
    State state {};
    std::array<TSNode, 8> recent;
    auto current = node;
    for (size_t count = 0; count < recent.size(); ++count) {
        if (stop.requested()) {
            return {};
        }
        current = ts_node_prev_named_sibling(current);
        const auto kind = typeOf(current);
        if (!isComment(kind) && !isAttribute(kind)) {
            while (count) {
                visit(state, recent[--count]);
            }
            return state;
        }
        recent[count] = current;
    }
    const auto parent = ts_node_parent(node);
    auto cursor = ts_tree_cursor_new(parent);
    const auto guard = qScopeGuard([&cursor] { ts_tree_cursor_delete(&cursor); });
    const auto start = ts_node_start_byte(node);
    // Start close to the declaration so many separately documented
    // declarations in the same module don't rescan each other's comments.
    uint32_t window = 4096;
    for (;;) {
        const auto from = start > window ? start - window : 0;
        bool complete = from <= ts_node_start_byte(parent);
        if (ts_tree_cursor_goto_first_child_for_byte(&cursor, from) < 0) {
            return {};
        }
        do {
            current = ts_tree_cursor_current_node(&cursor);
            if (stop.requested() || ts_node_eq(current, node)) {
                break;
            }
            if (!ts_node_is_named(current)) {
                continue;
            }
            const auto kind = typeOf(current);
            if (isComment(kind) || isAttribute(kind)) {
                visit(state, current);
            } else {
                state = {};
                complete = true;
            }
        } while (ts_tree_cursor_goto_next_sibling(&cursor));
        if (complete || stop.requested()) {
            return state;
        }
        ts_tree_cursor_reset(&cursor, parent);
        state = {};
        window = window > start / 2 ? start : window * 2;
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

// PHP's f(...) creates a callable. Passing ...$args actually invokes f.
inline bool phpCallableReference(TSNode node)
{
    const auto kind = typeOf(node);
    return (kind == "function_call_expression" || kind == "scoped_call_expression" ||
            kind == "member_call_expression" || kind == "nullsafe_member_call_expression") &&
        typeOf(firstNamed(field(node, "arguments"))) == "variadic_placeholder";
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
