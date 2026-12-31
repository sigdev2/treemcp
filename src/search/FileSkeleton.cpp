#include "FileSkeleton.hpp"

#include "Documentation.hpp"
#include "GrammarRules.hpp"
#include "Matches.hpp"
#include "ModulePaths.hpp"
#include "SingleFile.hpp"
#include "Syntax.hpp"
#include "TestDiscovery.hpp"

#include <QJsonArray>

#include <algorithm>
#include <optional>
#include <string_view>
#include <utility>
#include <variant>
#include <vector>

namespace treemcp {
namespace {

constexpr int MAX_DEPTH = 96;
constexpr qsizetype MAX_NAME_BYTES = 1024;

using namespace Syntax;

QString normalizeQualification(QString name)
{
    name.replace(" ::", "::").replace(":: ", "::");
    return name;
}

struct Text {
    QByteArray bytes;
    TSNode last {};
    bool clipped = false;

    void append(TSNode node, QByteArrayView token, qsizetype limit)
    {
        if (token.isEmpty() || clipped) {
            return;
        }
        if (!bytes.isEmpty() && ts_node_end_byte(last) < ts_node_start_byte(node) && bytes.size() < limit &&
            bytes.back() != '(' && bytes.back() != '[' && token.front() != ')' && token.front() != ']')
        {
            bytes.append(' ');
        }
        last = node;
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
    qsizetype index = -1;
    bool member = false;
};

struct Declarator {
    TSNode name {};
    bool function = false;
    TSNode parameters {};
};

TSNode innerDeclarator(TSNode node)
{
    const auto next = field(node, "declarator");
    const auto type = typeOf(node);
    if (ts_node_is_null(next) &&
        (type == "parenthesized_declarator" || type == "reference_declarator" ||
         type == "abstract_reference_declarator" || type == "attributed_declarator"))
    {
        return firstNamed(node);
    }
    return next;
}

TSNode conversionParameters(TSNode node)
{
    for (int depth = 0; depth < MAX_DEPTH && !ts_node_is_null(node); ++depth) {
        if (typeOf(node) == "abstract_function_declarator") {
            return field(node, "parameters");
        }
        node = innerDeclarator(node);
    }
    return {};
}

// Follow the declared name only. Parameter names and names in trailing return
// types are not candidates. The innermost operator distinguishes f() from (*f)().
Declarator declarator(TSNode node)
{
    bool function = false;
    TSNode parameters {};
    for (int depth = 0; depth < MAX_DEPTH && !ts_node_is_null(node); ++depth) {
        const auto type = typeOf(node);
        if (type == "identifier" || type == "field_identifier" || type == "type_identifier" ||
            type == "qualified_identifier" || type == "operator_name" || type == "destructor_name" ||
            type == "template_function" || type == "template_method" || type == "operator_cast" ||
            type == "structured_binding_declarator")
        {
            return { node, function || type == "operator_cast", parameters };
        }
        if (type == "function_declarator") {
            function = true;
            parameters = field(node, "parameters");
        } else if (type == "pointer_declarator" || type == "reference_declarator" || type == "array_declarator") {
            function = false;
        }
        node = innerDeclarator(node);
    }
    return {};
}

class OutlineBuilder {
public:
    OutlineBuilder(TSNode root, QByteArrayView bytes, const QJsonObject& options, const SearchStop& observer) :
            source(bytes),
            stop(observer),
            syntaxErrors(ts_node_has_error(root)),
            explicitRanges(options.value("explicitRanges").toBool()),
            documentation(options),
            maxEntries(options.value("maxEntries").toInt())
    {
    }

    std::optional<Scope>
        append(const Declaration& decl, qsizetype parent, bool named, bool container, const auto& renderSignature)
    {
        QJsonObject entry;
        if (!documentation.include(entry, decl.node, decl.body, source, stop, syntaxErrors)) {
            return Scope { decl.qualified, -1, container };
        }
        if (entries.size() == maxEntries) {
            full = true;
            return {};
        }
        Text signature;
        renderSignature(signature);
        entry.insert("kind", decl.kind);
        entry.insert("name", decl.name);
        entry.insert("qualifiedName", decl.qualified);
        entry.insert("parent", parent < 0 ? QJsonValue(QJsonValue::Null) : QJsonValue(parent));
        entry.insert("signature", QString::fromUtf8(signature.bytes));
        entry.insert("signatureTruncated", signature.clipped);
        entry.insert(explicitRanges ? "declarationRange" : "range", nodeRange(decl.range));
        if (explicitRanges && named) {
            entry.insert("nameRange", nodeRange(decl.identifier));
        }
        if (!SingleFile::appendEntry(entries, entry, remaining)) {
            full = true;
            return {};
        }
        docsClipped |= entry.value("documentation").toObject().value("summaryTruncated").toBool();
        signaturesClipped |= signature.clipped;
        return Scope { decl.qualified, entries.size() - 1, container };
    }

    QJsonObject result(const QString& issue) const
    {
        QJsonObject output { { "entries", entries },
                             { "truncated", full || docsClipped || signaturesClipped },
                             { "incomplete", !issue.isEmpty() },
                             { "hasSyntaxErrors", syntaxErrors },
                             { "entryBytes", SingleFile::ENTRY_BUDGET - remaining } };
        QJsonArray limits;
        if (!issue.isEmpty()) {
            output.insert("issue", issue);
            limits.append("analysis");
        }
        if (docsClipped) {
            limits.append("maxDocBytes");
        }
        if (full) {
            limits.append(entries.size() == maxEntries ? "maxEntries" : "outputBytes");
        }
        if (signaturesClipped) {
            limits.append("maxSignatureBytes");
        }
        output.insert("limitsReached", limits);
        return output;
    }

private:
    const QByteArrayView source;
    const SearchStop& stop;
    const bool syntaxErrors;
    const bool explicitRanges;
    Documentation documentation;
    const int maxEntries;
    QJsonArray entries;
    qsizetype remaining = SingleFile::ENTRY_BUDGET;
    bool full = false;
    bool docsClipped = false;
    bool signaturesClipped = false;
};

struct DeclarationStream {
    const DeclarationVisitor& visit;
    const DeclarationVisitor& filter;

    std::optional<Scope>
        append(Declaration& decl, bool named, bool container, int maxSignature, const auto& renderSignature) const
    {
        // A skipped parent still qualifies its children. Render only requested headers.
        if (named && (!filter || filter(decl))) {
            Text signature;
            if (maxSignature) {
                renderSignature(signature);
                decl.signature = signature.bytes;
                decl.clipped = signature.clipped;
            }
            if (!visit(decl)) {
                return {};
            }
        }
        return Scope { decl.qualified, -1, container || decl.kind == "impl" || decl.kind == "trait" };
    }
};

using DeclarationOutput = std::variant<DeclarationStream, OutlineBuilder*>;

class DeclarationWalker {
public:
    DeclarationWalker(
        QByteArrayView sourceBytes,
        const QJsonObject& options,
        const SearchStop& observer,
        DeclarationOutput destination) :
            source(sourceBytes),
            stop(observer),
            language(options.value("language").toString()),
            python(language == "python"),
            native(language == "cpp" || language == "c"),
            script(ModulePaths::scriptLanguage(language)),
            useHeaders(GrammarRules::handles(language)),
            testCallbacks(script && (options.value("operation") == "tests" || options.value("impact").toBool())),
            bindings(options.contains("kinds") || options.value("operation") == "source"),
            separator(native || language == "rust" ? "::" : "."),
            output(destination),
            maxSignature(options.value("maxSignatureBytes").toInt())
    {
    }

    QString extract(TSNode root)
    {
        walk(root, {}, 0);
        return issue;
    }

private:
    const QByteArrayView source;
    const SearchStop& stop;
    const QString language;
    const bool python;
    const bool native;
    const bool script;
    const bool useHeaders;
    const bool testCallbacks;
    const bool bindings;
    const QString separator;
    const DeclarationOutput output;
    const int maxSignature;
    std::vector<qsizetype> unnamedNamespaces;
    bool full = false;
    QString issue;

    void markIncomplete(const QString& message = QStringLiteral("Incomplete declaration"))
    {
        if (issue.isEmpty()) {
            issue = message;
        }
    }

    // Walk only header tokens, preserving punctuation and gaps between tokens.
    // Never take a raw slice through a block, even inside a default argument.
    void render(Text& text, TSNode node, uint32_t end, qsizetype limit, int depth = 0)
    {
        const auto type = typeOf(node);
        // Missing tokens have no spelling. The C++ grammar can insert one
        // before an empty braced default. Keep the actual tokens after it.
        if (ts_node_is_missing(node) || isComment(type) || type == "line_continuation" ||
            type == "field_initializer_list")
        {
            return;
        }
        if (depth >= MAX_DEPTH || ts_node_is_error(node)) {
            markIncomplete(depth >= MAX_DEPTH ? "Declaration depth limit reached" : "Syntax error in declaration");
            text.clipped = true;
            return;
        }
        if (type == "compound_statement" || type == "block" || type == "field_declaration_list" ||
            type == "enumerator_list" || type == "statement_block" || type == "class_body" ||
            ((type == "lambda" || type == "lambda_expression" || type == "closure_expression" ||
              scriptFunctionValue(type) || type == "func_literal" || (useHeaders && GrammarRules::closure(type))) &&
             ts_node_end_byte(node) <= end))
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

    bool identify(Declaration& decl, const Scope& parent, TSNode nameNode)
    {
        auto& name = decl.name;
        auto& identifier = decl.identifier;
        QString spelling;
        TSNode local = nameNode;
        if (ts_node_is_null(nameNode)) {
            spelling = name = QStringLiteral("(anonymous)");
        } else {
            if (language == "ruby" && typeOf(nameNode) == "scope_resolution") {
                local = field(nameNode, "name");
            }
            for (int depth = 0; native && typeOf(local) == "qualified_identifier"; ++depth) {
                if (depth >= MAX_DEPTH || stop.requested()) {
                    markIncomplete("Declaration depth limit reached");
                    return false;
                }
                local = field(local, "name");
            }
            if (ts_node_is_null(local)) {
                markIncomplete();
                return false;
            }
            identifier = sourceRange(local);
            uint32_t end = ts_node_end_byte(nameNode);
            if (typeOf(local) == "operator_cast") {
                decl.parameters = conversionParameters(local);
                if (ts_node_is_null(decl.parameters)) {
                    markIncomplete();
                    return false;
                }
                end = ts_node_start_byte(decl.parameters);
            }
            Text qualifiedText;
            render(qualifiedText, nameNode, end, MAX_NAME_BYTES);
            if (qualifiedText.clipped || qualifiedText.bytes.isEmpty()) {
                markIncomplete(
                    qualifiedText.clipped ? "Declaration name exceeds 1024 UTF-8 bytes" : "Missing declaration name");
                return false;
            }
            spelling = QString::fromUtf8(qualifiedText.bytes);
            if (language == "php" && decl.kind == "namespace") {
                spelling.replace('\\', '.');
            } else if (language == "csharp" && decl.kind == "namespace") {
                spelling = GrammarRules::qualifiedName(nameNode, source, MAX_NAME_BYTES, stop);
            } else if (language == "ruby" && typeOf(nameNode) == "scope_resolution") {
                spelling = normalizeQualification(std::move(spelling));
            }
            if (typeOf(local) == "operator_cast") {
                identifier.end_byte = ts_node_end_byte(qualifiedText.last);
                identifier.end_point = ts_node_end_point(qualifiedText.last);
            }
            if (typeOf(nameNode) == "qualified_identifier") {
                spelling = normalizeQualification(std::move(spelling));
            } else if (typeOf(nameNode) == "nested_identifier") {
                spelling.replace(" .", ".").replace(". ", ".");
            }
            name = spelling;
            if (!ts_node_eq(local, nameNode)) {
                Text localText;
                render(localText, local, end, MAX_NAME_BYTES);
                name = QString::fromUtf8(localText.bytes);
            }
        }
        auto& qualified = decl.qualified;
        qualified = std::move(spelling);
        if (qualified.startsWith("::")) {
            qualified.remove(0, 2);
        } else if (!parent.qualified.isEmpty()) {
            qualified.prepend(parent.qualified + separator);
        }
        if (language == "ruby") {
            qualified.replace("::", ".");
        }
        // Each UTF-16 code unit produces at most three UTF-8 bytes.
        if (name.isEmpty() || qualified.isEmpty() ||
            (qualified.size() > MAX_NAME_BYTES / 3 && qualified.toUtf8().size() > MAX_NAME_BYTES))
        {
            markIncomplete(
                name.isEmpty() || qualified.isEmpty() ? "Missing declaration name"
                                                      : "Qualified name exceeds 1024 UTF-8 bytes");
            return false;
        }
        return true;
    }

    std::optional<Scope>
        add(const Scope& parent,
            const QString& kind,
            TSNode nameNode,
            TSNode range,
            const auto& renderSignature,
            TSNode body = TSNode {},
            TSNode function = TSNode {},
            TSNode parameters = TSNode {},
            std::span<const TSNode> equations = std::span<const TSNode> {})
    {
        const bool container = kind == "class" || kind == "struct" || kind == "union" || kind == "interface" ||
            ((language == "java" || useHeaders) && kind == "enum") || kind == "opaque" ||
            (useHeaders && (kind == "extension" || kind == "trait" || kind == "field" || kind == "module"));
        auto extent = sourceRange(range);
        if (!equations.empty()) {
            extent.end_byte = ts_node_end_byte(equations.back());
            extent.end_point = ts_node_end_point(equations.back());
        }
        const bool member = parent.member || (native && typeOf(nameNode) == "qualified_identifier");
        Declaration decl { kind, {}, {}, {}, extent, {}, false, member, body, function, parameters, equations, range };
        if (!identify(decl, parent, nameNode)) {
            return {};
        }
        decl.unnamedNamespaces = unnamedNamespaces;
        const bool named = !ts_node_is_null(nameNode);
        const auto* stream = std::get_if<DeclarationStream>(&output);
        auto scope = stream
            ? stream->append(decl, named, container, maxSignature, renderSignature)
            : std::get<OutlineBuilder*>(output)->append(decl, parent.index, named, container, renderSignature);
        full = !scope;
        return scope;
    }

    void definition(TSNode node, TSNode outer, const Scope& parent, int depth, const QString& kind)
    {
        TSNode body = field(node, "body");
        TSNode name = field(node, "name");
        TSNode parameters {};
        if (native && kind == "function") {
            const auto decl = declarator(field(node, "declarator"));
            name = decl.name;
            parameters = decl.parameters;
            if (ts_node_is_null(body)) {
                body = firstNamed(node, "try_statement");
            }
        }
        if (kind == "impl") {
            name = field(node, "type");
        }
        if ((python && ts_node_is_null(body)) ||
            ((python || kind == "function" || kind == "alias") && ts_node_is_null(name)))
        {
            markIncomplete();
            return;
        }
        const auto header = [&](Text& signature) {
            const auto end = ts_node_is_null(body) ? ts_node_end_byte(node) : ts_node_start_byte(body);
            render(signature, outer, end, maxSignature);
        };
        Scope container = parent;
        if (language == "go" && typeOf(node) == "method_declaration") {
            const auto receiver = field(node, "receiver");
            if (!ts_node_is_null(receiver)) {
                auto type = field(firstNamed(receiver, "parameter_declaration"), "type");
                if (typeOf(type) == "pointer_type") {
                    type = firstNamed(type);
                }
                if (!ts_node_is_null(type)) {
                    Text text;
                    render(text, type, ts_node_end_byte(type), MAX_NAME_BYTES);
                    container.qualified = QString::fromUtf8(text.bytes);
                    container.member = true;
                }
            }
        }
        const auto scope =
            add(container, kind, name, outer, header, body, kind == "function" ? node : TSNode {}, parameters);
        if (!scope || ts_node_is_null(body)) {
            return;
        }
        if (language == "cpp" && kind == "namespace" && ts_node_is_null(name)) {
            unnamedNamespaces.push_back(parent.qualified.isEmpty() ? 0 : parent.qualified.size() + separator.size());
            walk(body, *scope, depth + 1);
            unnamedNamespaces.pop_back();
        } else if ((kind != "enum" || language == "java") && (!native || kind != "function")) {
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
        std::optional<Text> prefix;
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
                    markIncomplete();
                    return true;
                }
                const auto header = [&](Text& signature) {
                    if (!prefix) {
                        render(prefix.emplace(), outer, ts_node_start_byte(first), maxSignature);
                    }
                    signature = *prefix;
                    if (!signature.clipped) {
                        render(signature, item, ts_node_end_byte(item), maxSignature);
                    }
                };
                QString kind = parent.member ? "field" : "variable";
                if (typeOf(node) == "type_definition") {
                    kind = QStringLiteral("alias");
                } else if (decl.function) {
                    // With a trailing semicolon the C++ grammar can parse an empty
                    // inline method body as a field's braced initializer.
                    const auto body = field(node, "default_value");
                    if (language == "cpp" && !separateRanges && typeOf(node) == "field_declaration" &&
                        typeOf(body) == "initializer_list" && ts_node_is_null(firstNamed(body)) && !hasToken(node, "="))
                    {
                        add(parent, "function", decl.name, outer, header, body, node, decl.parameters);
                        return !full && !stop.requested();
                    }
                    kind = QStringLiteral("prototype");
                }
                add(parent, kind, decl.name, separateRanges ? item : outer, header);
            }
            return !full && !stop.requested();
        });
    }

    static QString declarationKind(TSNode node, std::string_view type)
    {
        if (type == "function_declaration" || type == "generator_function_declaration" || type == "function_item" ||
            type == "method_definition" || type == "method_declaration" || type == "constructor_declaration" ||
            type == "compact_constructor_declaration")
        {
            return ts_node_is_null(field(node, "body")) ? "prototype" : "function";
        }
        if (type == "function_signature" || type == "function_signature_item" || type == "method_signature" ||
            type == "abstract_method_signature")
        {
            return "prototype";
        }
        if (type == "class_declaration" || type == "abstract_class_declaration" || type == "record_declaration") {
            return "class";
        }
        if (type == "interface_declaration") {
            return "interface";
        }
        if (type == "impl_item") {
            return "impl";
        }
        if (type == "mod_item") {
            return "module";
        }
        if (type == "internal_module") {
            return "namespace";
        }
        if (type == "trait_item") {
            return "trait";
        }
        if (type == "enum_declaration" || type == "enum_item") {
            return "enum";
        }
        if (type == "union_item") {
            return "union";
        }
        if (type == "struct_item") {
            return "struct";
        }
        if (type == "type_spec" || type == "type_alias" || type == "type_alias_declaration" || type == "type_item") {
            return "type";
        }
        return {};
    }

    void otherDefinition(TSNode node, TSNode outer, const Scope& parent, int depth)
    {
        const auto type = typeOf(node);
        if (type == "enum_constant" && language == "java") {
            const auto body = field(node, "body");
            const auto name = field(node, "name");
            if (!ts_node_is_null(body) && !ts_node_is_null(name)) {
                Text text;
                render(text, name, ts_node_end_byte(name), MAX_NAME_BYTES);
                if (text.clipped || text.bytes.isEmpty()) {
                    markIncomplete();
                    return;
                }
                Scope constant = parent;
                constant.qualified += separator + QString::fromUtf8(text.bytes);
                walk(body, constant, depth + 1);
            }
            return;
        } else if (script && type == "variable_declarator") {
            const auto value = scriptValue(field(node, "value"));
            if (scriptWrapper(typeOf(value))) {
                markIncomplete("Declaration depth limit reached");
                return;
            }
            if (scriptFunctionValue(typeOf(value)) && typeOf(field(node, "name")) == "identifier") {
                const auto body = field(value, "body");
                if (ts_node_is_null(body)) {
                    markIncomplete();
                    return;
                }
                const auto header = [&](Text& signature) {
                    render(signature, node, ts_node_start_byte(body), maxSignature);
                };
                auto scope = add(parent, "function", field(node, "name"), node, header, body, value);
                if (scope) {
                    walk(body, *scope, depth + 1);
                }
            }
            return;
        }
        // Only graph requests that enter test callbacks need their local
        // helpers. Keep the enclosing scope for lexical name resolution.
        if (testCallbacks && type == "call_expression") {
            const auto callback = TestDiscovery::callback(node, true, source);
            if (!ts_node_is_null(callback.body)) {
                walk(callback.body, parent, depth + 1);
            }
            return;
        }
        if (const auto kind = declarationKind(node, type); !kind.isEmpty()) {
            definition(node, outer, parent, depth, kind);
            return;
        }
        // Rust blocks are expressions and may occur in initializers, arguments
        // or match arms. A closure owns a separate, unnamed function body.
        const bool rustExpression = language == "rust" && type != "closure_expression" &&
            (type.ends_with("_expression") || type == "let_declaration" || type == "arguments" ||
             type == "match_block" || type == "match_arm");
        const bool wrapper = type == "export_statement" || type == "ambient_declaration";
        if (!rustExpression && !wrapper && type != "enum_body" && type != "enum_body_declarations" &&
            type != "switch_body" && type != "switch_case" && type != "switch_default" && type != "catch_clause" &&
            type != "finally_clause" && type != "else_clause" && type != "program" && type != "source_file" &&
            type != "class_body" && type != "interface_body" && type != "declaration_list" && type != "block" &&
            type != "statement_block" && type != "constructor_body" && type != "type_declaration" &&
            type != "lexical_declaration" && type != "variable_declaration" && type != "statement_list" &&
            !type.ends_with("_statement"))
        {
            return;
        }
        children(node, [&](TSNode child, std::string_view) {
            if (ts_node_is_named(child) && !ts_node_is_extra(child)) {
                walk(child, parent, depth + 1, wrapper ? outer : TSNode {});
            }
            return !full && !stop.requested();
        });
    }

    // The Haskell grammar emits one sibling per equation. Group while the
    // cursor is on their common parent, never across a lexical boundary.
    void members(TSNode node, const Scope& parent, int depth)
    {
        Scope current = parent;
        std::vector<TSNode> equations;
        QByteArrayView previous;
        const auto flush = [&] {
            if (!equations.empty()) {
                inspect(equations.front(), current, depth, equations);
                equations.clear();
            }
        };
        children(node, [&](TSNode child, std::string_view) {
            if (full || stop.requested()) {
                return false;
            }
            if (!ts_node_is_named(child) || ts_node_is_extra(child) || isComment(typeOf(child))) {
                return true;
            }
            if (language == "haskell" && typeOf(child) == "function" && !ts_node_is_null(field(child, "match"))) {
                const auto name = GrammarRules::equationName(child);
                if (!ts_node_is_null(name)) {
                    const auto spelling =
                        source.sliced(ts_node_start_byte(name), ts_node_end_byte(name) - ts_node_start_byte(name));
                    if (spelling != previous) {
                        flush();
                    }
                    if (equations.size() == 4096) {
                        markIncomplete("Equation limit reached");
                        return false;
                    }
                    previous = spelling;
                    equations.push_back(child);
                    return !full;
                }
            }
            flush();
            if (language == "php" && typeOf(child) == "namespace_definition") {
                current = parent;
            }
            if (!full) {
                inspect(child, current, depth);
            }
            return !full;
        });
        if (!full && !stop.requested()) {
            flush();
        }
    }

    void inspect(TSNode node, Scope& parent, int depth, std::span<const TSNode> equations = std::span<const TSNode> {})
    {
        if (depth >= MAX_DEPTH) {
            markIncomplete("Declaration depth limit reached");
            return;
        }
        if (GrammarRules::closure(typeOf(node))) {
            return;
        }
        if (language == "haskell" && typeOf(node) == "signature" && !ts_node_is_null(field(node, "names"))) {
            const auto header = [&](Text& signature) { render(signature, node, ts_node_end_byte(node), maxSignature); };
            children(field(node, "names"), [&](TSNode item, std::string_view key) {
                if (key == "name") {
                    add(parent, "prototype", typeOf(item) == "prefix_id" ? firstNamed(item) : item, node, header);
                }
                return !full && !stop.requested();
            });
            return;
        }
        const auto decl = GrammarRules::header(language, node, source);
        const bool binding = decl.kind == "variable" || decl.kind == "import";
        if (decl.kind.isEmpty() || (binding && !bindings)) {
            if (ts_node_named_child_count(node)) {
                members(node, parent, depth + 1);
            }
            return;
        }
        if (binding && ts_node_is_null(decl.name)) {
            markIncomplete();
            return;
        }
        auto owner = parent;
        if (!ts_node_is_null(decl.receiver)) {
            Text receiver;
            render(receiver, decl.receiver, ts_node_end_byte(decl.receiver), MAX_NAME_BYTES);
            if (receiver.clipped || receiver.bytes.isEmpty()) {
                markIncomplete("Incomplete receiver");
                return;
            }
            if (!owner.qualified.isEmpty()) {
                owner.qualified += separator;
            }
            owner.qualified += QString::fromUtf8(receiver.bytes);
            owner.member = true;
        }
        const auto header = [&](Text& signature) {
            const auto before = ts_node_is_null(decl.stopBefore) ? decl.body : decl.stopBefore;
            if (binding) {
                render(signature, decl.name, ts_node_end_byte(decl.name), maxSignature);
            } else {
                render(
                    signature,
                    node,
                    ts_node_is_null(before) ? ts_node_end_byte(node) : ts_node_start_byte(before),
                    maxSignature);
            }
        };
        auto scope =
            add(owner,
                decl.kind,
                decl.name,
                node,
                header,
                decl.body,
                decl.kind == "function" ? node : TSNode {},
                {},
                equations);
        if (!scope) {
            return;
        }
        if (bindings && language == "kotlin" && typeOf(node) == "class_declaration") {
            const auto constructor = firstNamed(node, "primary_constructor");
            if (!ts_node_is_null(constructor)) {
                members(constructor, *scope, depth + 1);
            }
        }
        if (binding) {
            members(node, parent, depth + 1);
        } else if (!equations.empty()) {
            for (const auto equation : equations) {
                if (full || stop.requested()) {
                    break;
                }
                members(equation, *scope, depth + 1);
            }
        } else if (!ts_node_is_null(decl.body)) {
            members(decl.body, *scope, depth + 1);
        } else if (typeOf(node) == "file_scoped_namespace_declaration") {
            members(node, *scope, depth + 1);
        } else if (language == "php" && decl.kind == "namespace") {
            parent = *scope;
        }
    }

    void walk(TSNode node, const Scope& parent, int depth, TSNode wrapper = TSNode {})
    {
        if (depth >= MAX_DEPTH) {
            markIncomplete("Declaration depth limit reached");
            return;
        }
        const auto type = typeOf(node);
        const TSNode outer = ts_node_is_null(wrapper) ? node : wrapper;
        if (useHeaders) {
            members(node, parent, depth + 1);
            return;
        }
        if (!python && !native) {
            otherDefinition(node, outer, parent, depth);
            return;
        }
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
                    markIncomplete();
                }
                return;
            }
            // Compound statements can introduce definitions even inside functions.
            if (type != "module" && type != "block" && !type.ends_with("_statement") && !type.ends_with("_clause")) {
                return;
            }
        } else {
            // At namespace scope the C++ grammar can parse T (*p)() = value
            // as two nested calls. Restrict recovery to a single pointer name.
            if (language == "cpp" && type == "expression_statement") {
                const auto expression = firstNamed(node);
                const auto left =
                    typeOf(expression) == "assignment_expression" ? field(expression, "left") : expression;
                const auto inner = field(left, "function");
                const auto arguments = field(inner, "arguments");
                const auto pointer = firstNamed(arguments);
                const auto name = field(pointer, "argument");
                if (typeOf(left) == "call_expression" && typeOf(inner) == "call_expression" &&
                    typeOf(pointer) == "pointer_expression" && hasToken(pointer, "*") && typeOf(name) == "identifier" &&
                    ts_node_is_null(namedChild(arguments, 1)))
                {
                    add(parent, "variable", name, outer, [&](Text& signature) {
                        render(signature, outer, ts_node_end_byte(left), maxSignature);
                    });
                }
                return;
            }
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

TSNode nativeBinding(TSNode node, bool parameter)
{
    const auto decl = declarator(node);
    return !parameter && decl.function ? TSNode {} : decl.name;
}

qsizetype Declaration::localOffset() const
{
    // Out-of-class conversion operators retain the local source spelling
    // while the qualified name normalizes spaces around scope separators.
    if (qualified.endsWith(name)) {
        return qualified.size() - name.size();
    }
    const auto normalized = normalizeQualification(name);
    return qualified.endsWith(normalized) ? qualified.size() - normalized.size() : 0;
}

QString visitDeclarations(
    TSNode root,
    QByteArrayView source,
    const QJsonObject& arguments,
    const SearchStop& stop,
    const DeclarationVisitor& visit,
    const DeclarationVisitor& filter)
{
    return DeclarationWalker(source, arguments, stop, DeclarationStream { visit, filter }).extract(root);
}

QJsonObject fileSkeleton(TSNode root, QByteArrayView source, const QJsonObject& arguments, const SearchStop& stop)
{
    OutlineBuilder outline(root, source, arguments, stop);
    const auto issue = DeclarationWalker(source, arguments, stop, &outline).extract(root);
    return outline.result(issue);
}

} // namespace treemcp
