#include "NodeAt.hpp"

#include "Matches.hpp"
#include "SearchPlan.hpp"
#include "Syntax.hpp"

#include <QJsonArray>
#include <QStringDecoder>

#include <algorithm>
#include <deque>

namespace treemcp {
namespace {

qsizetype offset(QByteArrayView source, const QJsonObject& plan, const SearchStop& stop)
{
    if (plan.contains("startByte")) {
        return plan.value("startByte").toInt();
    }
    qsizetype start = 0;
    const int row = plan.value("row").toInt();
    for (int i = 0; i < row; ++i) {
        const auto newline = source.indexOf('\n', start);
        if (newline < 0 || stop.requested()) {
            return -1;
        }
        start = newline + 1;
    }
    const auto newline = source.indexOf('\n', start);
    const auto position = start + plan.value("column").toInt();
    return newline >= 0 && position > newline ? -1 : position;
}

QJsonObject describe(TSNode node, std::string_view field)
{
    QJsonObject result { { "type", QString::fromUtf8(ts_node_type(node)) }, { "range", nodeRange(node) } };
    if (!field.empty()) {
        result.insert("field", QString::fromUtf8(field.data(), static_cast<qsizetype>(field.size())));
    }
    return result;
}

} // namespace

QJsonObject
    nodeAt(const QByteArray& source, const TSLanguage* language, const QJsonObject& plan, const SearchStop& stop)
{
    const auto position = offset(source, plan, stop);
    if (position < 0 || position > source.size() ||
        (position < source.size() && (static_cast<unsigned char>(source[position]) & 0xc0U) == 0x80U))
    {
        return SearchPlan::failure("invalid", "Expected an in-file UTF-8 byte boundary or EOF");
    }
    const auto [tree, error] = parseTree(source, language, stop);
    if (!tree) {
        return SearchPlan::failure("failed", error);
    }
    const auto root = ts_tree_root_node(tree.get());
    const auto byte = static_cast<uint32_t>(position);
    const auto parents = plan.value("maxAncestors").toInt();
    const auto children = plan.value("maxChildren").toInt();
    const auto textLimit = plan.value("maxTextBytes").toInt();
    QJsonObject data { { "hasSyntaxErrors", ts_node_has_error(root) } };
    QJsonArray limits;
    std::deque<QJsonObject> path;
    TSNode selected {};
    auto cursor = ts_tree_cursor_new(root);
    const auto guard = qScopeGuard([&] { ts_tree_cursor_delete(&cursor); });
    // Only descend through half-open ranges containing this byte. A gap
    // or anonymous punctuation leaves the enclosing named node selected.
    for (int depth = 0; !stop.requested(); ++depth) {
        const auto node = ts_tree_cursor_current_node(&cursor);
        if (byte < ts_node_start_byte(node) || byte >= ts_node_end_byte(node)) {
            break;
        }
        if (depth == 512) {
            data.insert("incomplete", true);
            limits = QJsonArray { "syntaxDepth" };
            selected = {};
            break;
        }
        if (ts_node_is_named(node)) {
            const auto* field = ts_tree_cursor_current_field_name(&cursor);
            path.push_front(describe(node, field ? field : ""));
            selected = node;
            if (static_cast<int>(path.size()) > parents + 1) {
                path.pop_back();
                if (limits.isEmpty()) {
                    limits.append("maxAncestors");
                }
            }
        }
        if (ts_tree_cursor_goto_first_child_for_byte(&cursor, byte) < 0) {
            break;
        }
    }
    QJsonObject evidence;
    if (!ts_node_is_null(selected)) {
        auto node = path.front();
        path.pop_front();
        if (textLimit) {
            const auto start = ts_node_start_byte(selected);
            const auto size = ts_node_end_byte(selected) - start;
            auto length = std::min(size, static_cast<uint32_t>(textLimit));
            if (length < size) {
                limits.append("maxTextBytes");
                while (length && (static_cast<unsigned char>(source[start + length]) & 0xc0U) == 0x80U) {
                    --length;
                }
            }
            QStringDecoder decoder(QStringDecoder::Utf8, QStringDecoder::Flag::ConvertInitialBom);
            const QString text = decoder.decode(QByteArrayView(source).sliced(start, length));
            node.insert("text", text);
            node.insert("textTruncated", length < size);
        }
        evidence.insert("node", node);
        QJsonArray ancestors;
        for (const auto& parent : path) {
            ancestors.append(parent);
        }
        evidence.insert("ancestors", ancestors);
        if (children) {
            QJsonArray context;
            Syntax::children(selected, [&](TSNode child, std::string_view field) {
                if (ts_node_is_named(child) && !ts_node_is_missing(child)) {
                    if (context.size() == children) {
                        limits.append("maxChildren");
                        return false;
                    }
                    context.append(describe(child, field));
                }
                return !stop.requested();
            });
            evidence.insert("children", context);
        }
    }
    data.insert("evidence", evidence);
    data.insert("empty", evidence.isEmpty());
    data.insert("truncated", !limits.isEmpty() && !data.contains("incomplete"));
    data.insert("limitsReached", limits);
    return data;
}
} // namespace treemcp
