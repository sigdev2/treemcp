#include "FileSkeleton.hpp"

#include "Matches.hpp"
#include "SingleFile.hpp"

#include <QJsonArray>
#include <QScopeGuard>

#include <algorithm>
#include <optional>
#include <string_view>

namespace treemcp {
namespace {

constexpr int MAX_DEPTH = 96;
constexpr qsizetype MAX_NAME_BYTES = 1024;

std::string_view typeOf(TSNode node)
{
    return ts_node_is_null(node) ? "" : ts_node_type(node);
}

TSNode field(TSNode node, std::string_view key)
{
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

struct Text {
    QByteArray bytes;
    uint32_t previousEnd = 0;
    bool clipped = false;

    void append(TSNode node, QByteArrayView token, qsizetype limit)
    {
        if (token.isEmpty() || clipped) {
            return;
        }
        if (!bytes.isEmpty() && previousEnd < ts_node_start_byte(node) && bytes.size() < limit && bytes.back() != '(' &&
            bytes.back() != '[' && token.front() != ')' && token.front() != ']')
        {
            bytes.append(' ');
        }
        previousEnd = ts_node_end_byte(node);
        qsizetype length = std::min(token.size(), limit - bytes.size());
        clipped = length < token.size();
        while (clipped && length > 0 && (static_cast<unsigned char>(token[length]) & 0xc0U) == 0x80U) {
            --length;
        }
        bytes.append(token.data(), length);
    }
};

struct Scope {
    QString qualified;
    QJsonValue index = QJsonValue::Null;
    bool member = false;
};

struct Declarator {
    TSNode name {};
    bool function = false;
};

// Follow the declared name only. Parameter names and names in trailing return
// types are not candidates. The innermost operator distinguishes f() from (*f)().
Declarator declarator(TSNode node)
{
    bool function = false;
    for (int depth = 0; depth < MAX_DEPTH && !ts_node_is_null(node); ++depth) {
        const auto type = typeOf(node);
        if (type == "identifier" || type == "field_identifier" || type == "type_identifier" ||
            type == "qualified_identifier" || type == "operator_name" || type == "destructor_name" ||
            type == "template_function" || type == "template_method" || type == "operator_cast")
        {
            return { node, function || type == "operator_cast" };
        }
        if (type == "function_declarator") {
            function = true;
        } else if (type == "pointer_declarator" || type == "reference_declarator" || type == "array_declarator") {
            function = false;
        }
        TSNode next = field(node, "declarator");
        if (ts_node_is_null(next) &&
            (type == "parenthesized_declarator" || type == "reference_declarator" || type == "attributed_declarator"))
        {
            children(node, [&](TSNode child, std::string_view) {
                if (ts_node_is_named(child) && !ts_node_is_extra(child)) {
                    next = child;
                    return false;
                }
                return true;
            });
        }
        node = next;
    }
    return {};
}

class Outline {
public:
    Outline(QByteArrayView sourceBytes, const QJsonObject& options, const SearchStop& observer) :
            source(sourceBytes),
            stop(observer),
            python(options.value("language") == "python"),
            maxEntries(options.value("maxEntries").toInt()),
            maxSignature(options.value("maxSignatureBytes").toInt())
    {
    }

    QJsonObject extract(TSNode root)
    {
        walk(root, {}, 0);
        return { { "entries", entries },
                 { "truncated", truncated },
                 { "incomplete", incomplete },
                 { "hasSyntaxErrors", ts_node_has_error(root) } };
    }

private:
    const QByteArrayView source;
    const SearchStop& stop;
    const bool python;
    const int maxEntries;
    const int maxSignature;
    QJsonArray entries;
    qsizetype remaining = SingleFile::ENTRY_BUDGET;
    bool truncated = false;
    bool incomplete = false;
    bool full = false;

    // Walk only header tokens, preserving punctuation and gaps between tokens.
    // Never take a raw slice through a block, even inside a default argument.
    void render(Text& text, TSNode node, uint32_t end, qsizetype limit, int depth = 0)
    {
        const auto type = typeOf(node);
        // Missing tokens have no spelling. The C++ grammar can insert one
        // before an empty braced default. Keep the actual tokens after it.
        if (ts_node_is_missing(node) || type == "comment" || type == "line_continuation" ||
            type == "field_initializer_list")
        {
            return;
        }
        if (depth >= MAX_DEPTH || ts_node_is_error(node)) {
            incomplete = true;
            text.clipped = true;
            return;
        }
        if (type == "compound_statement" || type == "block" || type == "field_declaration_list" ||
            type == "enumerator_list" || type == "lambda" || type == "lambda_expression")
        {
            text.append(node, "...", limit);
            return;
        }
        if (ts_node_child_count(node) == 0) {
            const auto start = ts_node_start_byte(node);
            text.append(node, source.sliced(start, std::min(end, ts_node_end_byte(node)) - start), limit);
            return;
        }
        children(node, [&](TSNode child, std::string_view) {
            if (text.clipped || ts_node_start_byte(child) >= end || stop.requested()) {
                return false;
            }
            render(text, child, end, limit, depth + 1);
            return true;
        });
    }

    std::optional<Scope>
        add(const Scope& parent, const QString& kind, TSNode nameNode, TSNode range, const Text& signature)
    {
        if (entries.size() == maxEntries) {
            full = truncated = true;
            return {};
        }
        QString name;
        QString spelling;
        if (ts_node_is_null(nameNode)) {
            spelling = name = QStringLiteral("(anonymous)");
        } else {
            TSNode local = nameNode;
            for (int depth = 0; typeOf(local) == "qualified_identifier"; ++depth) {
                if (depth >= MAX_DEPTH || stop.requested()) {
                    incomplete = true;
                    return {};
                }
                local = field(local, "name");
            }
            if (ts_node_is_null(local)) {
                incomplete = true;
                return {};
            }
            uint32_t end = ts_node_end_byte(nameNode);
            if (typeOf(local) == "operator_cast") {
                const auto params = field(local, "declarator");
                if (!ts_node_is_null(params)) {
                    end = ts_node_start_byte(params);
                }
            }
            Text qualifiedText;
            render(qualifiedText, nameNode, end, MAX_NAME_BYTES);
            if (qualifiedText.clipped || qualifiedText.bytes.isEmpty()) {
                incomplete = true;
                return {};
            }
            spelling = QString::fromUtf8(qualifiedText.bytes);
            name = spelling;
            if (!ts_node_eq(local, nameNode)) {
                Text localText;
                render(localText, local, end, MAX_NAME_BYTES);
                name = QString::fromUtf8(localText.bytes);
            }
        }
        QString qualified = spelling;
        if (qualified.startsWith("::")) {
            qualified.remove(0, 2);
        } else if (!parent.qualified.isEmpty()) {
            qualified.prepend(parent.qualified + (python ? "." : "::"));
        }
        if (name.isEmpty() || qualified.isEmpty() || qualified.toUtf8().size() > MAX_NAME_BYTES) {
            incomplete = true;
            return {};
        }
        const QJsonObject entry { { "kind", kind },
                                  { "name", name },
                                  { "qualifiedName", qualified },
                                  { "parent", parent.index },
                                  { "range", nodeRange(range) },
                                  { "signature", QString::fromUtf8(signature.bytes) },
                                  { "signatureTruncated", signature.clipped } };
        if (!SingleFile::appendEntry(entries, entry, remaining)) {
            full = truncated = true;
            return {};
        }
        truncated |= signature.clipped;
        return Scope { qualified, entries.size() - 1, kind == "class" || kind == "struct" || kind == "union" };
    }

    void definition(TSNode node, TSNode outer, const Scope& parent, int depth, const QString& kind)
    {
        const TSNode body = field(node, "body");
        TSNode name = field(node, "name");
        if (!python && kind == "function") {
            name = declarator(field(node, "declarator")).name;
        }
        if ((python && ts_node_is_null(body)) ||
            ((python || kind == "function" || kind == "alias") && ts_node_is_null(name)))
        {
            incomplete = true;
            return;
        }
        Text signature;
        const auto end = ts_node_is_null(body) ? ts_node_end_byte(node) : ts_node_start_byte(body);
        render(signature, outer, end, maxSignature);
        const auto scope = add(parent, kind, name, outer, signature);
        if (scope && !ts_node_is_null(body) && (python || (kind != "function" && kind != "enum"))) {
            walk(body, *scope, depth + 1);
        }
    }

    void declaration(TSNode node, TSNode outer, const Scope& parent, int depth)
    {
        const TSNode first = field(node, "declarator");
        const TSNode type = field(node, "type");
        const bool inlineType = !ts_node_is_null(type) && !ts_node_is_null(field(type, "body"));
        if (inlineType) {
            walk(type, parent, depth + 1);
        }
        if (ts_node_is_null(first) || full) {
            return;
        }
        // Shared type and template prefix for e.g. "int a, *b, f();".
        Text prefix;
        render(prefix, outer, ts_node_start_byte(first), maxSignature);
        // The type and its members already occupy the start of "struct S { ... } s;".
        bool separateRanges = inlineType;
        children(node, [&](TSNode child, std::string_view key) {
            if (key == "declarator" && !ts_node_eq(child, first)) {
                separateRanges = true;
            }
            return !separateRanges && !stop.requested();
        });
        children(node, [&](TSNode child, std::string_view key) {
            if (key == "declarator") {
                TSNode item = child;
                if (typeOf(item) == "init_declarator") {
                    item = field(item, "declarator");
                }
                const auto decl = declarator(item);
                if (ts_node_is_null(decl.name)) {
                    incomplete = true;
                    return true;
                }
                Text signature = prefix;
                if (!signature.clipped) {
                    render(signature, item, ts_node_end_byte(item), maxSignature);
                }
                QString kind = parent.member ? "field" : "variable";
                if (typeOf(node) == "type_definition") {
                    kind = QStringLiteral("alias");
                } else if (decl.function) {
                    kind = QStringLiteral("prototype");
                }
                add(parent, kind, decl.name, separateRanges ? item : outer, signature);
            }
            return !full && !stop.requested();
        });
    }

    void walk(TSNode node, const Scope& parent, int depth, TSNode wrapper = TSNode {})
    {
        if (depth >= MAX_DEPTH) {
            incomplete = true;
            return;
        }
        const auto type = typeOf(node);
        const TSNode outer = ts_node_is_null(wrapper) ? node : wrapper;
        if (type == "function_definition") {
            definition(node, outer, parent, depth, QStringLiteral("function"));
            return;
        }
        if (python) {
            if (type == "class_definition") {
                definition(node, outer, parent, depth, QStringLiteral("class"));
                return;
            }
            if (type == "decorated_definition") {
                const auto inner = field(node, "definition");
                if (!ts_node_is_null(inner)) {
                    walk(inner, parent, depth + 1, node);
                } else {
                    incomplete = true;
                }
                return;
            }
            // Compound statements can introduce definitions even inside functions.
            if (type != "module" && type != "block" && !type.ends_with("_statement") && !type.ends_with("_clause")) {
                return;
            }
        } else {
            if (type == "declaration" || type == "field_declaration" || type == "type_definition") {
                declaration(node, outer, parent, depth);
                return;
            }
            if (type == "namespace_definition" || type == "class_specifier" || type == "struct_specifier" ||
                type == "union_specifier" || type == "enum_specifier" || type == "alias_declaration")
            {
                definition(
                    node,
                    outer,
                    parent,
                    depth,
                    QString::fromLatin1(type.data(), static_cast<qsizetype>(type.find('_'))));
                return;
            }
            if (type != "translation_unit" && type != "declaration_list" && type != "field_declaration_list" &&
                type != "template_declaration" && type != "friend_declaration" && type != "linkage_specification" &&
                !type.starts_with("preproc_"))
            {
                return;
            }
        }
        const bool wrap = type == "template_declaration" || type == "friend_declaration";
        children(node, [&](TSNode child, std::string_view) {
            if (ts_node_is_named(child) && !ts_node_is_extra(child)) {
                walk(child, parent, depth + 1, wrap ? outer : TSNode {});
            }
            return !full && !stop.requested();
        });
    }
};

} // namespace

QJsonObject fileSkeleton(TSNode root, QByteArrayView source, const QJsonObject& arguments, const SearchStop& stop)
{
    return Outline(source, arguments, stop).extract(root);
}

} // namespace treemcp
