#include "GrammarRules.hpp"

#include "Syntax.hpp"

namespace treemcp::GrammarRules {
namespace {
using namespace Syntax;

TSNode either(TSNode preferred, TSNode fallback)
{
    return ts_node_is_null(preferred) ? fallback : preferred;
}

QByteArrayView bytes(TSNode node, QByteArrayView source)
{
    return ts_node_is_null(node)
        ? QByteArrayView()
        : source.sliced(ts_node_start_byte(node), ts_node_end_byte(node) - ts_node_start_byte(node));
}

Header function(TSNode name, TSNode body)
{
    return { ts_node_is_null(body) ? "prototype" : "function", name, body };
}

Header ruby(TSNode node)
{
    const auto type = typeOf(node);
    const auto name = field(node, "name");
    const auto body = field(node, "body");
    if (type == "module" || type == "class") {
        return { type == "module" ? "module" : "class", name, body, either(body, token(node, "end")) };
    }
    if (type == "method" || type == "singleton_method") {
        // Even an empty method is executable. Its grammar omits body_statement.
        const auto object = field(node, "object");
        const auto end = either(token(node, ";"), either(token(node, "="), either(body, token(node, "end"))));
        return { "function", name, either(body, node), end, typeOf(object) == "self" ? TSNode {} : object };
    }
    if (type == "assignment") {
        const auto left = field(node, "left");
        const auto kind = typeOf(left);
        if (kind == "identifier" || kind == "constant" || kind == "instance_variable" || kind == "class_variable" ||
            kind == "global_variable")
        {
            return { "variable", left };
        }
    }
    return {};
}

Header kotlin(TSNode node)
{
    const auto type = typeOf(node);
    const auto name = field(node, "name");
    if (type == "class_declaration" || type == "object_declaration" || type == "companion_object") {
        const auto body = either(firstNamed(node, "class_body"), firstNamed(node, "enum_class_body"));
        // Empty enums can have an ordinary class body or no body at all.
        const auto modifier = firstNamed(firstNamed(node, "modifiers"), "class_modifier");
        const bool enumeration = typeOf(body) == "enum_class_body" || hasToken(modifier, "enum");
        const auto kind = hasToken(node, "interface") ? "interface" : enumeration ? "enum" : "class";
        return { kind, either(name, token(node, "companion")), body };
    }
    if (type == "function_declaration") {
        auto decl = function(name, firstNamed(node, "function_body"));
        children(node, [&](TSNode child, std::string_view) {
            if (typeOf(child) == "user_type" || typeOf(child) == "nullable_type") {
                decl.receiver = child;
            }
            return !ts_node_eq(child, name);
        });
        return decl;
    }
    if (type == "secondary_constructor") {
        return function(token(node, "constructor"), firstNamed(node, "block"));
    }
    if (type == "type_alias") {
        return { "alias", field(node, "type") };
    }
    if (type == "variable_declaration" ||
        (type == "class_parameter" && (!ts_node_is_null(token(node, "val")) || !ts_node_is_null(token(node, "var")))))
    {
        return { "variable", firstNamed(node, "identifier") };
    }
    return {};
}

Header swift(TSNode node)
{
    const auto type = typeOf(node);
    const auto name = field(node, "name");
    const auto body = field(node, "body");
    if (type == "class_declaration") {
        for (const auto* kind : { "struct", "enum", "extension" }) {
            if (!ts_node_is_null(token(node, kind))) {
                return { kind, name, body };
            }
        }
        return { "class", name, body };
    }
    if (type == "protocol_declaration") {
        return { "interface", name, body };
    }
    if (type == "function_declaration" || type == "protocol_function_declaration") {
        return function(name, body);
    }
    if (type == "init_declaration") {
        return function(token(node, "init"), body);
    }
    if (type == "typealias_declaration") {
        return { "alias", name };
    }
    if (type == "pattern" && !ts_node_is_null(field(node, "bound_identifier"))) {
        return { "variable", field(node, "bound_identifier") };
    }
    return {};
}

Header haskell(TSNode node)
{
    const auto type = typeOf(node);
    auto name = field(node, "name");
    if (type == "function" && !ts_node_is_null(field(node, "match"))) {
        return { "function", equationName(node), node, field(node, "match") };
    }
    if (type == "signature" && !ts_node_is_null(name)) {
        return { "prototype", equationName(node) };
    }
    if (type == "bind" && !ts_node_is_null(name)) {
        return { "variable", name };
    }
    if (type == "type_synonym" || type == "data_type" || type == "newtype" || type == "class") {
        return { "type", name, field(node, "declarations"), token(node, "=") };
    }
    return {};
}

Header zig(TSNode node)
{
    const auto type = typeOf(node);
    if (type == "function_declaration") {
        return function(field(node, "name"), field(node, "body"));
    }
    if (type == "test_declaration") {
        const auto label = firstNamed(node);
        const bool named = typeOf(label) == "identifier" || typeOf(label) == "string";
        return { "test", named ? label : TSNode {}, firstNamed(node, "block") };
    }
    if (type == "variable_declaration") {
        const auto name = firstNamed(node, "identifier");
        Header decl { "variable", name };
        children(node, [&](TSNode child, std::string_view) {
            const auto kind = typeOf(child);
            if (kind == "struct_declaration" || kind == "enum_declaration" || kind == "union_declaration" ||
                kind == "opaque_declaration")
            {
                decl = { QString::fromLatin1(kind.data(), static_cast<qsizetype>(kind.find('_'))),
                         name,
                         child,
                         token(child, "{") };
                return false;
            }
            return true;
        });
        return decl;
    }
    return {};
}

Header phpOrCSharp(TSNode node)
{
    const auto type = typeOf(node);
    const auto name = field(node, "name");
    const auto body = field(node, "body");
    // A braced global PHP namespace adds no component to qualified names.
    if (type == "namespace_definition" && ts_node_is_null(name)) {
        return {};
    }
    if (type == "namespace_definition" || type == "namespace_declaration" ||
        type == "file_scoped_namespace_declaration")
    {
        return { "namespace", name, body, token(node, ";") };
    }
    if (type == "class_declaration" || type == "record_declaration") {
        return { "class", name, body };
    }
    if (type == "interface_declaration" || type == "struct_declaration" || type == "enum_declaration" ||
        type == "trait_declaration")
    {
        return { QString::fromLatin1(type.data(), static_cast<qsizetype>(type.find('_'))), name, body };
    }
    if (type == "method_declaration" || type == "constructor_declaration" || type == "local_function_statement" ||
        type == "function_definition")
    {
        return function(name, body);
    }
    if (type == "property_declaration" && !ts_node_is_null(name)) {
        return { "field", name, either(field(node, "accessors"), field(node, "value")) };
    }
    if (type == "accessor_declaration") {
        return function(name, body);
    }
    if (type == "variable_declarator" || type == "property_element") {
        return { "variable", name };
    }
    if (type == "assignment_expression" && typeOf(field(node, "left")) == "variable_name") {
        return { "variable", field(node, "left") };
    }
    return {};
}
} // namespace

bool handles(const QString& language)
{
    return language == "ruby" || language == "kotlin" || language == "swift" || language == "php" ||
        language == "haskell" || language == "zig" || language == "csharp";
}

bool closure(std::string_view type)
{
    return type == "lambda_literal" || type == "anonymous_function" || type == "anonymous_method_expression" ||
        type == "lambda_expression" || type == "lambda" || type == "lambda_case" || type == "lambda_cases" ||
        type == "arrow_function" || type == "anonymous_class";
}

JavaName javaName(TSNode declaration, QByteArrayView source, qsizetype limit, const SearchStop& stop)
{
    // Package annotations and comments can precede the name.
    TSNode name {};
    children(declaration, [&](TSNode child, std::string_view) {
        if (typeOf(child) == "identifier" || typeOf(child) == "scoped_identifier") {
            name = child;
            return false;
        }
        return !stop.requested();
    });
    return { name, qualifiedName(name, source, limit, stop) };
}

QString qualifiedName(TSNode name, QByteArrayView source, qsizetype limit, const SearchStop& stop)
{
    if (ts_node_is_null(name)) {
        return {};
    }
    // Preserve tokens (including spaces inside Kotlin backticks) and ignore
    // layout between them. Keep the original node for spelling and ranges.
    const bool ruby = typeOf(name) == "scope_resolution";
    QByteArray key;
    const bool complete = walkCursor(name, stop, [&](TSNode node, int, const TSTreeCursor&) {
        const auto type = typeOf(node);
        if (type == "scoped_identifier" || type == "qualified_name" || type == "qualified_identifier" ||
            type == "use_wildcard" || type == "scope_resolution")
        {
            return WalkStep::Descend;
        }
        if (isComment(type)) {
            return WalkStep::Skip;
        }
        const auto token = bytes(node, source);
        const bool pathToken = ruby ? type == "constant" || type == "::"
                                    : type == "identifier" || type == "." || type == "::" || type == "crate" ||
                type == "self" || type == "super" || type == "*";
        if (!pathToken || token.isEmpty() || key.size() + token.size() > limit) {
            key.clear();
            return WalkStep::Stop;
        }
        key.append(token);
        return WalkStep::Skip;
    });
    return complete ? QString::fromUtf8(key) : QString();
}

TSNode equationName(TSNode node)
{
    auto name = field(node, "name");
    if (ts_node_is_null(name)) {
        name = field(firstNamed(node, "infix"), "operator");
    }
    if (typeOf(name) == "prefix_id" || typeOf(name) == "infix_id") {
        return firstNamed(name);
    }
    return name;
}

TSNode importName(const QString& language, TSNode node, QByteArrayView source)
{
    const auto type = typeOf(node);
    if (language == "ruby" && type == "call" && ts_node_is_null(field(node, "receiver"))) {
        const auto method = bytes(field(node, "method"), source);
        if (method == "require" || method == "require_relative") {
            const auto arg = firstNamed(field(node, "arguments"));
            if (typeOf(arg) == "string" && ts_node_is_null(firstNamed(arg, "interpolation"))) {
                return arg;
            }
        }
    } else if (language == "zig" && type == "builtin_function" && bytes(firstNamed(node), source) == "@import") {
        return firstNamed(firstNamed(node, "arguments"), "string");
    } else if (language == "kotlin" && type == "import") {
        return either(firstNamed(node, "identifier"), firstNamed(node, "qualified_identifier"));
    } else if (language == "swift" && type == "import_declaration") {
        return firstNamed(node, "identifier");
    } else if (language == "php" && type == "namespace_use_clause") {
        return either(field(node, "alias"), firstNamed(node));
    } else if (language == "haskell" && type == "import") {
        return either(field(node, "alias"), field(node, "module"));
    } else if (language == "csharp" && type == "using_directive") {
        return either(field(node, "name"), firstNamed(node));
    }
    return {};
}

Header header(const QString& language, TSNode node, QByteArrayView source)
{
    const auto imported = importName(language, node, source);
    if (!ts_node_is_null(imported)) {
        return { "import", imported };
    }
    if (language == "ruby") {
        return ruby(node);
    }
    if (language == "swift") {
        return swift(node);
    }
    if (language == "kotlin") {
        return kotlin(node);
    }
    if (language == "haskell") {
        return haskell(node);
    }
    if (language == "zig") {
        return zig(node);
    }
    return phpOrCSharp(node);
}

} // namespace treemcp::GrammarRules
