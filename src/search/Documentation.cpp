#include "Documentation.hpp"

#include "GrammarRules.hpp"
#include "Matches.hpp"
#include "SingleFile.hpp"
#include "Syntax.hpp"

namespace treemcp {
namespace {
using namespace Syntax;

QByteArrayView text(TSNode node, QByteArrayView source)
{
    if (ts_node_is_null(node)) {
        return {};
    }
    return source.sliced(ts_node_start_byte(node), ts_node_end_byte(node) - ts_node_start_byte(node));
}

TSNode docstring(TSNode body)
{
    const auto statement = firstNamed(body);
    if (typeOf(statement) != "expression_statement" || !ts_node_is_null(namedChild(statement, 1))) {
        return {};
    }
    auto value = firstNamed(statement);
    while (typeOf(value) == "parenthesized_expression" && ts_node_is_null(namedChild(value, 1))) {
        value = firstNamed(value);
    }
    return typeOf(value) == "string" ? value : TSNode {};
}

bool marker(const QString& language, QByteArrayView comment)
{
    if (language == "ruby") {
        return comment.startsWith('#') && !comment.startsWith("#!");
    }
    if (language == "haskell") {
        return comment.startsWith("-- |") || comment.startsWith("{-|");
    }
    if (language == "go") {
        return (comment.startsWith("//") && !comment.startsWith("//go:")) || comment.startsWith("/*");
    }
    if (language == "c" || language == "cpp") {
        if (comment.startsWith("//!") || comment.startsWith("/*!")) {
            return !comment.startsWith("//!<") && !comment.startsWith("/*!<");
        }
    }
    if (comment.startsWith("///") && !comment.startsWith("////") && !comment.startsWith("///<")) {
        return language == "c" || language == "cpp" || language == "zig" || language == "swift" || language == "rust" ||
            language == "csharp";
    }
    return language != "zig" && comment.startsWith("/**") && !comment.startsWith("/***") && !comment.startsWith("/**<");
}

// Some grammars include the newline in a line comment. Count it once.
bool adjacent(TSNode before, TSNode after, QByteArrayView source)
{
    const auto end = ts_node_end_byte(before);
    const auto start = ts_node_start_byte(after);
    if (start < end) {
        return false;
    }
    int lines = end && source[end - 1] == '\n' ? 1 : 0;
    for (const char c : source.sliced(end, start - end)) {
        if (c == '\n') {
            ++lines;
        } else if (c != ' ' && c != '\t' && c != '\r') {
            return false;
        }
    }
    return lines <= 1;
}

TSNode anchor(TSNode node)
{
    for (;;) {
        const auto parent = ts_node_parent(node);
        const auto kind = typeOf(parent);
        if (kind != "export_statement" && kind != "lexical_declaration" && kind != "variable_declaration" &&
            kind != "declaration" && kind != "type_declaration" && kind != "field_declaration" &&
            kind != "template_declaration" && kind != "type_definition" && kind != "init_declarator" &&
            kind != "linkage_specification")
        {
            break;
        }
        node = parent;
    }
    return node;
}

TSRange leading(TSNode node, const QString& language, QByteArrayView source, const SearchStop& stop)
{
    if (language == "haskell") {
        const auto signature = ts_node_prev_named_sibling(node);
        if (typeOf(node) == "function" && typeOf(signature) == "signature" &&
            !ts_node_is_null(field(signature, "name")) && adjacent(signature, node, source) &&
            text(GrammarRules::equationName(signature), source) == text(GrammarRules::equationName(node), source))
        {
            node = signature;
        }
        const auto parent = ts_node_parent(node);
        if (typeOf(parent) == "declarations" && ts_node_is_null(ts_node_prev_named_sibling(node))) {
            node = parent;
        }
    }
    struct Group {
        TSNode last;
        TSRange range;
    };
    const auto group = leadingTrivia<Group>(node, stop, [&](Group& current, TSNode part) {
        auto& range = current.range;
        const auto kind = typeOf(part);
        const auto bytes = text(part, source);
        const auto attribute = language == "rust" && kind == "attribute_item" ? firstNamed(part) : TSNode {};
        const bool rustDoc = text(firstNamed(attribute), source) == "doc" && hasToken(attribute, "=");
        if (range.end_byte && !adjacent(current.last, part, source)) {
            range = {};
        }
        const bool consecutive = range.end_byte && range.end_byte == ts_node_end_byte(current.last);
        current.last = part;
        if (!rustDoc && isAttribute(kind)) {
            return;
        }
        const auto start = ts_node_start_byte(part);
        const auto column = ts_node_start_point(part).column;
        if ((!rustDoc && !marker(language, bytes)) || !source.sliced(start - column, column).trimmed().isEmpty()) {
            range = {};
            return;
        }
        // Only consecutive line comments extend a group. Attributes can
        // separate a completed group from its declaration.
        if (!consecutive || rustDoc || bytes.startsWith("/*") || language == "haskell") {
            range = sourceRange(part);
        } else {
            range.end_byte = ts_node_end_byte(part);
            range.end_point = ts_node_end_point(part);
        }
    });
    return group.range.end_byte && adjacent(group.last, node, source) ? group.range : TSRange {};
}
} // namespace

Documentation::Documentation(const QJsonObject& options) :
        language(options.value("language").toString()),
        enabled(options.value("documentation").toBool()),
        missing(options.value("missingDocs").toBool()),
        limit(options.value("maxDocBytes").toInt())
{
}

bool Documentation::include(
    QJsonObject& entry,
    TSNode node,
    TSNode body,
    QByteArrayView source,
    const SearchStop& stop,
    bool syntaxErrors,
    bool supported)
{
    if (!enabled) {
        return true;
    }
    TSRange range {};
    if (supported && !syntaxErrors) {
        if (language == "python") {
            const auto literal = docstring(body);
            if (!ts_node_is_null(literal)) {
                const auto prefix = text(firstNamed(literal, "string_start"), source);
                if (!prefix.contains('f') && !prefix.contains('F') && !prefix.contains('b') && !prefix.contains('B') &&
                    !prefix.contains('t') && !prefix.contains('T'))
                {
                    range = sourceRange(literal);
                }
            }
        } else {
            const auto owner = anchor(node);
            // Inside a Go type group, a spec's own comment overrides the group comment.
            if (language == "go" && (typeOf(node) == "type_spec" || typeOf(node) == "type_alias")) {
                range = leading(node, language, source, stop);
            }
            if (!range.end_byte) {
                if (!ts_node_eq(owner, previousAnchor)) {
                    previousAnchor = owner;
                    previousRange = leading(owner, language, source, stop);
                }
                range = previousRange;
            }
        }
    }
    const bool present = range.end_byte != 0;
    if (missing && (present || !supported || syntaxErrors)) {
        return false;
    }
    QJsonObject doc { { "status",
                        !supported         ? "unsupported"
                            : syntaxErrors ? "incomplete"
                            : present      ? "present"
                                           : "missing" } };
    if (present) {
        const auto summary = SingleFile::prefixRange(range, source, limit);
        doc.insert("range", nodeRange(range));
        doc.insert("summaryRange", nodeRange(summary));
        doc.insert(
            "summary",
            QString::fromUtf8(source.sliced(summary.start_byte, summary.end_byte - summary.start_byte)));
        doc.insert("summaryTruncated", summary.end_byte != range.end_byte);
    }
    entry.insert("documentation", doc);
    return true;
}
} // namespace treemcp
