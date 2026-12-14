#ifndef TREEMCP_SYNTAX_HPP
#define TREEMCP_SYNTAX_HPP

#include <QScopeGuard>
#include <tree_sitter/api.h>

#include <string_view>

namespace treemcp::Syntax {
inline std::string_view typeOf(TSNode node)
{
    return ts_node_is_null(node) ? "" : ts_node_type(node);
}

inline TSNode field(TSNode node, std::string_view key)
{
    if (ts_node_is_null(node)) {
        return {};
    }
    return ts_node_child_by_field_name(node, key.data(), static_cast<uint32_t>(key.size()));
}

// A cursor keeps walks over wide modules and parameter lists linear.
template<class Visitor>
void children(TSNode node, const Visitor& visit)
{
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

} // namespace treemcp::Syntax
#endif // TREEMCP_SYNTAX_HPP
