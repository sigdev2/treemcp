#include "GraphIndex.hpp"

#include "FileSkeleton.hpp"
#include "GrammarRules.hpp"
#include "Matches.hpp"
#include "ModulePaths.hpp"
#include "Syntax.hpp"
#include "TestDiscovery.hpp"

#include <utility>

namespace treemcp::Graph {
namespace {

using namespace Syntax;
using namespace ModulePaths;
constexpr qsizetype MAX_FUNCTIONS = 16384;
constexpr qsizetype MAX_SITES = 65536;
constexpr int MAX_DEPTH = 96;

bool hasToken(TSNode node, std::string_view token)
{
    bool found = false;
    children(node, [&](TSNode child, std::string_view) {
        found = typeOf(child) == token;
        return !found;
    });
    return found;
}

// Only this pass holds handles into the current tree. Nested functions own their
// own calls, even when a surrounding function also contains a call to that name.
class Collector {
public:
    Collector(Index& data, const QByteArray& bytes) :
            index(data),
            source(bytes),
            file(data.files.last())
    {
    }

    QString run(TSNode root)
    {
        const auto issue =
            visitDeclarations(root, source, index.arguments, index.stop, [&](const Declaration& declaration) {
                const auto& name = declaration.qualified;
                if (declaration.kind == "field" && index.language == "cpp") {
                    if (!index.charge(name.size())) {
                        return false;
                    }
                    index.fields.insert(name);
                }
                const auto node = declaration.function;
                const auto body = declaration.body;
                if (ts_node_is_null(node) || ts_node_is_null(body)) {
                    return true;
                }
                const bool member = declaration.member;
                if (index.functions.size() == MAX_FUNCTIONS || !index.charge(name.size())) {
                    index.full = true;
                    return false;
                }
                bool internal = false;
                bool dynamic = false;
                bool fixed = false;
                children(node, [&](TSNode child, std::string_view) {
                    const auto type = typeOf(child);
                    if (type == "storage_class_specifier" && text(child) == "static" && !member) {
                        internal = true;
                    }
                    if (type == "virtual") {
                        dynamic = true;
                    }
                    if (type == "modifiers") {
                        children(child, [&](TSNode token, std::string_view) {
                            fixed |=
                                typeOf(token) == "static" || typeOf(token) == "private" || typeOf(token) == "final";
                            return !index.stop.requested();
                        });
                    }
                    if (type == "static" || type == "static_modifier") {
                        fixed = true;
                    }
                    if (type == "modifier" && index.language == "csharp") {
                        dynamic |= hasToken(child, "virtual") || hasToken(child, "override");
                    }
                    return !ts_node_eq(child, body) && !index.stop.requested();
                });
                dynamic |= (index.language == "java" || index.script) && member && !fixed;
                if (declaration.equations.empty()) {
                    definitions.insert(node.id, { index.functions.size(), body, declaration.parameters });
                } else {
                    for (const auto equation : declaration.equations) {
                        if (!index.charge(0)) {
                            return false;
                        }
                        definitions.insert(equation.id, { index.functions.size(), equation, {} });
                    }
                }
                index.functions.append({ index.files.size() - 1,
                                         name,
                                         declaration.range,
                                         dynamic,
                                         internal || name.contains("(anonymous)") });
                auto& function = index.functions.last();
                if (index.includeTests) {
                    function.testKind =
                        TestDiscovery::classify(declaration, index.language, file.path, source, index.stop);
                }
                function.instanceOnly = (index.language == "ruby" && typeOf(node) == "method" && member) ||
                    (index.language == "php" && member && !fixed);
                function.singleton = typeOf(node) == "singleton_method" || (index.language == "php" && member && fixed);
                return true;
            });
        if (!index.full) {
            walk(root, -1, file.scope, 0);
            if (!index.full && !index.stop.requested() && visited != definitions.size() && walkIssue.isEmpty()) {
                walkIssue = QStringLiteral("Could not inspect every indexed function body");
            }
        }
        return issue.isEmpty() ? walkIssue : issue;
    }

private:
    struct Definition {
        qsizetype id;
        TSNode body;
        TSNode parameters;
    };
    Index& index;
    const QByteArray& source;
    File& file;
    QHash<const void*, Definition> definitions;
    QString walkIssue;
    qsizetype visited = 0;

    // Anonymous framework callbacks and Zig blocks can own sites, but they
    // do not introduce callable names in the module's symbol table.
    bool testBody(TSNode node, qsizetype scope, int depth)
    {
        const bool zig = index.language == "zig";
        TestDiscovery::Callback callback;
        if (zig) {
            callback.body = firstNamed(node, "block");
            const auto label = firstNamed(node);
            callback.name = "test";
            if (typeOf(label) == "identifier" || typeOf(label) == "string") {
                callback.name += " " + text(label);
            }
        } else {
            callback = TestDiscovery::callback(node, index.script, source);
        }
        if (ts_node_is_null(callback.body)) {
            return false;
        }
        if (index.functions.size() == MAX_FUNCTIONS || !index.charge(callback.name.size())) {
            index.full = true;
            return true;
        }
        const auto inner = childScope(scope);
        qsizetype owner = -1;
        if (!callback.suite) {
            owner = index.functions.size();
            auto& fn = index.functions.emplaceBack(
                Function { index.files.size() - 1, callback.name, sourceRange(node), false, true });
            fn.synthetic = true;
            fn.testKind = zig ? "block" : "callback";
            fn.bodyScope = inner;
        }
        names(callback.parameters, index.scopes[inner]);
        walk(callback.body, owner, inner, depth + 1);
        return true;
    }

    qsizetype childScope(qsizetype parent)
    {
        auto& scope = index.scopes.emplaceBack();
        scope.parent = parent;
        scope.namePrefix = index.scopes.at(parent).namePrefix;
        return index.scopes.size() - 1;
    }

    QString text(TSNode node)
    {
        if (ts_node_is_null(node)) {
            return {};
        }
        const auto start = ts_node_start_byte(node);
        const auto length = ts_node_end_byte(node) - start;
        if (length > 1024) {
            walkIssue = QStringLiteral("Graph token exceeds 1024 UTF-8 bytes");
            return {};
        }
        return QString::fromUtf8(source.constData() + start, length);
    }

    void bind(Bindings& scope, const QString& name, const Target& target = Target {}, uint32_t start = 0)
    {
        if (name.isEmpty() || !index.charge(name.size() + target.domain.size() + target.name.size())) {
            return;
        }
        if (target.domain.isEmpty() || scope.imports.contains(name)) {
            if (!scope.shadowed.contains(name)) {
                scope.shadowed.insert(name, start);
            }
        } else {
            scope.imports.insert(name, target);
        }
    }

    void pythonImport(TSNode node, Bindings& bindings, bool conditional)
    {
        const bool from = typeOf(node) == "import_from_statement";
        const auto path = pythonModule(file.path, text(field(node, "module_name")));
        children(node, [&](TSNode child, std::string_view key) {
            if (key == "name") {
                const bool aliased = typeOf(child) == "aliased_import";
                const auto name = text(aliased ? field(child, "name") : child);
                const auto local = aliased ? text(field(child, "alias")) : name;
                const auto head = local.section('.', 0, 0);
                if (bindings.pythonClasses.remove(head) && conditional) {
                    bind(bindings, head);
                }
                if (from && path.isEmpty() && typeOf(field(node, "module_name")) == "relative_import") {
                    bind(bindings, local, { name, {}, false, conditional });
                } else if (from) {
                    bind(bindings, local, { path, name, false, conditional });
                } else {
                    bind(bindings, local, { QString(name).replace('.', '/'), {}, false, conditional });
                }
            }
            return !index.full && !index.stop.requested();
        });
    }

    void scriptExports(TSNode node)
    {
        // Re-exports have a source module, not a local binding.
        if (!ts_node_is_null(field(node, "source")) || hasToken(node, "type")) {
            return;
        }
        const auto clause = firstNamed(node, "export_clause");
        if (ts_node_is_null(clause)) {
            return;
        }
        children(clause, [&](TSNode item, std::string_view) {
            if (typeOf(item) == "export_specifier" && !hasToken(item, "type")) {
                const auto local = text(field(item, "name"));
                const auto alias = field(item, "alias");
                const auto name = ts_node_is_null(alias) ? local : text(alias);
                if (!name.isEmpty() && !local.isEmpty() && index.charge(local.size() + name.size())) {
                    file.exports.insert(name, local);
                }
            }
            return !index.full && !index.stop.requested();
        });
    }

    void scriptImport(TSNode node, Bindings& bindings)
    {
        // Type-only imports contribute module paths but no callable bindings.
        if (hasToken(node, "type")) {
            return;
        }
        const auto literal = text(field(node, "source"));
        const auto path = literal.mid(1, literal.size() - 2);
        if (!path.startsWith("./") && !path.startsWith("../")) {
            return;
        }
        const auto domain = relative(file.path, path);
        const bool inferExtension = !explicitScriptExtension(domain);
        const auto clause = firstNamed(node, "import_clause");
        if (typeOf(clause) != "import_clause") {
            return;
        }
        children(clause, [&](TSNode group, std::string_view) {
            if (typeOf(group) == "named_imports") {
                children(group, [&](TSNode item, std::string_view) {
                    if (typeOf(item) == "import_specifier" && !hasToken(item, "type")) {
                        const auto name = text(field(item, "name"));
                        const auto alias = field(item, "alias");
                        bind(bindings, ts_node_is_null(alias) ? name : text(alias), { domain, name, inferExtension });
                    }
                    return !index.full && !index.stop.requested();
                });
            }
            return !index.full && !index.stop.requested();
        });
    }

    qsizetype varScope(qsizetype scope, qsizetype owner) const
    {
        if (owner >= 0) {
            return index.functions.at(owner).bodyScope;
        }
        while (scope != file.scope && !index.scopes.at(scope).namespaceScope) {
            scope = index.scopes.at(scope).parent;
        }
        return scope;
    }

    // A Python capture is a single name. Class names, keyword labels and dotted
    // value patterns are references. The captures belong to the enclosing scope.
    void pythonPattern(TSNode node, Bindings& bindings, int depth = 0)
    {
        if (depth >= MAX_DEPTH) {
            walkIssue = QStringLiteral("Graph depth limit reached");
            return;
        }
        const auto type = typeOf(node);
        children(node, [&](TSNode child, std::string_view key) {
            const auto part = typeOf(child);
            if (key != "key" && part.ends_with("_pattern")) {
                pythonPattern(child, bindings, depth + 1);
            } else if (part == "dotted_name" && type != "class_pattern" && key != "key") {
                const auto name = text(child);
                if (!name.contains('.') && name != "_") {
                    bind(bindings, name);
                }
            } else if (part == "identifier" && (type == "as_pattern" || type == "splat_pattern")) {
                bind(bindings, text(child));
            }
            return !index.full && !index.stop.requested();
        });
    }

    void names(TSNode node, Bindings& bindings, int depth = 0)
    {
        if (ts_node_is_null(node) || index.full || index.stop.requested()) {
            return;
        }
        if (depth >= MAX_DEPTH) {
            walkIssue = QStringLiteral("Graph depth limit reached");
            return;
        }
        const auto type = typeOf(node);
        if (type == "identifier" || type == "shorthand_property_identifier_pattern" ||
            type == "shorthand_field_identifier")
        {
            bind(bindings, text(node), {}, index.native ? ts_node_start_byte(node) : 0);
        } else if (type == "pair_pattern") {
            names(field(node, "value"), bindings, depth + 1);
        } else if (type == "assignment_pattern" || type == "object_assignment_pattern") {
            names(field(node, "left"), bindings, depth + 1);
        } else if (
            type != "attribute" && type != "subscript" && type != "field_expression" && type != "member_expression" &&
            type != "type" && type != "function_declarator")
        {
            children(node, [&](TSNode child, std::string_view key) {
                if (ts_node_is_named(child) && key != "type" && key != "value" && key != "default_value" &&
                    key != "condition")
                {
                    names(child, bindings, depth + 1);
                }
                return !index.full && !index.stop.requested();
            });
        } else if (type == "function_declarator") {
            const auto inner = field(node, "declarator");
            if (typeOf(inner) != "identifier") {
                names(inner, bindings, depth + 1);
            }
        }
    }

    // Avoid returning the body of an immediately invoked lambda, arguments
    // in a computed receiver, or arbitrary expressions inside a subscript.
    bool simpleCallee(TSNode node, QString& spelling, int depth)
    {
        if (ts_node_is_null(node)) {
            return false;
        }
        const auto type = typeOf(node);
        if (isComment(type)) {
            return true;
        }
        if (!ts_node_is_named(node) || type == "identifier" || type == "property_identifier" ||
            type == "field_identifier" || type == "namespace_identifier" || type == "type_identifier" ||
            type == "this" || type == "self" || type == "crate" || type == "super")
        {
            const auto token = text(node);
            if (token.isEmpty()) {
                return false;
            }
            spelling += token;
            if (spelling.size() > 1024) {
                walkIssue = QStringLiteral("Callee name exceeds 1024 characters");
                return false;
            }
            return true;
        }
        if (depth >= MAX_DEPTH ||
            (type != "attribute" && type != "member_expression" && type != "field_expression" &&
             type != "selector_expression" && type != "qualified_identifier" && type != "scoped_identifier" &&
             type != "nested_identifier" && type != "pointer_expression" && type != "parenthesized_expression"))
        {
            return false;
        }
        bool simple = true;
        children(node, [&](TSNode child, std::string_view) {
            simple = !index.stop.requested() && simpleCallee(child, spelling, depth + 1);
            return simple;
        });
        return simple;
    }

    QString spellingOf(TSNode node)
    {
        QString spelling;
        if (simpleCallee(node, spelling, 0)) {
            return spelling;
        }
        const auto type = typeOf(node);
        const auto last = field(
            node,
            type == "attribute"               ? "attribute"
                : type == "member_expression" ? "property"
                                              : "field");
        if (typeOf(last) == "identifier" || typeOf(last) == "property_identifier" || typeOf(last) == "field_identifier")
        {
            return QStringLiteral("(expression).") + text(last);
        }
        return QStringLiteral("(expression)");
    }

    void call(TSNode node, qsizetype owner, qsizetype scope)
    {
        const bool java = typeOf(node) == "method_invocation";
        const auto function = field(node, java ? "name" : "function");
        if (ts_node_is_null(function)) {
            walkIssue = QStringLiteral("Missing call target");
            return;
        }
        auto type = typeOf(function);
        auto spelling = spellingOf(function);
        // Keep the original spelling on the wire. Only unwrap a bare identifier.
        int parentheses = 0;
        if (type == "parenthesized_expression") {
            auto inner = function;
            int depth = 0;
            while (depth < MAX_DEPTH && typeOf(inner) == "parenthesized_expression") {
                inner = firstNamed(inner);
                ++depth;
            }
            if (typeOf(inner) == "identifier" && spelling.size() == text(inner).size() + 2 * depth &&
                spelling.startsWith('(') && spelling.endsWith(')'))
            {
                type = typeOf(inner);
                parentheses = depth;
            }
        }
        QString reason;
        if (java && !ts_node_is_null(field(node, "object"))) {
            const auto object = field(node, "object");
            spelling = spellingOf(object) + "." + spelling;
            if (typeOf(object) != "identifier") {
                reason = "dynamic";
            }
        } else if (type == "field_expression" || type == "selector_expression") {
            reason = "dynamic";
        } else if (
            type != "identifier" && type != "qualified_identifier" && type != "scoped_identifier" &&
            type != "attribute" && type != "member_expression")
        {
            reason = "indirect";
        }
        if (!parentheses && spelling.contains("(expression)") && reason.isEmpty()) {
            reason = spelling.startsWith("(expression).") ? "dynamic" : "indirect";
        }
        if (spelling.isEmpty()) {
            walkIssue = QStringLiteral("Missing call target");
            return;
        }
        if (index.sites.size() == MAX_SITES || !index.charge(spelling.size())) {
            index.full = true;
            return;
        }
        index.sites.append({ owner, scope, spelling, sourceRange(node), reason, parentheses });
    }

    void importBinding(TSNode node, Bindings& bindings, const QString& group = {})
    {
        const auto type = typeOf(node);
        if (type == "package_header" && index.language == "kotlin") {
            file.domain = text(firstNamed(node, "qualified_identifier"));
        } else if (type == "header" && index.language == "haskell") {
            file.domain = text(field(node, "module"));
        } else if (type == "import" && index.language == "haskell") {
            const auto moduleName = text(field(node, "module"));
            const auto alias = text(field(node, "alias"));
            bind(bindings, alias.isEmpty() ? moduleName : alias, { moduleName, {} });
        } else if (type == "import" && index.language == "kotlin" && !hasToken(node, "*")) {
            const auto path = text(firstNamed(node, "qualified_identifier"));
            const auto name = path.section('.', -1);
            const auto alias = text(firstNamed(node, "identifier"));
            bind(bindings, alias.isEmpty() ? name : alias, { ".", path });
        } else if (type == "using_directive") {
            const auto alias = field(node, "name");
            if (!ts_node_is_null(alias)) {
                const auto target = namedChild(node, 1);
                bind(bindings, text(alias), { file.domain, text(target) });
            }
        } else if (type == "namespace_use_clause") {
            const auto path = group + text(firstNamed(node)).replace('\\', '.');
            const auto alias = text(field(node, "alias"));
            bind(bindings, alias.isEmpty() ? path.section('.', -1) : alias, { file.domain, path });
        } else if (type == "variable_declaration" && index.language == "zig") {
            const auto name = text(firstNamed(node, "identifier"));
            const auto imported =
                GrammarRules::importName(index.language, firstNamed(node, "builtin_function"), source);
            auto path = text(imported);
            if (path.startsWith('"') && path.endsWith(".zig\"")) {
                auto target = module(relative(file.path, path.mid(1, path.size() - 2)));
                bind(bindings, name, { target, {} });
            } else if (GrammarRules::header(index.language, node, source).kind == "variable") {
                bind(bindings, name);
            }
        }
    }

    // Return only simple names and qualified paths. Never copy the
    // contents of a computed receiver, lambda, subscript or argument.
    QString callee(TSNode node, int depth = 0)
    {
        const auto type = typeOf(node);
        if (depth >= MAX_DEPTH || ts_node_is_null(node) || index.stop.requested()) {
            return {};
        }
        if (type == "identifier" || type == "simple_identifier" || type == "variable" || type == "operator" ||
            type == "name" || type == "constant" || type == "self" || type == "relative_scope" || type == "qualified" ||
            type == "qualified_name")
        {
            return text(node);
        }
        if (type == "generic_name" || type == "navigation_suffix" || type == "infix_id" || type == "prefix_id") {
            return callee(firstNamed(node), depth + 1);
        }
        if (type == "navigation_expression" || type == "member_access_expression" || type == "field_expression") {
            auto base = firstNamed(node);
            const auto member = namedChild(node, 1);
            const auto left = callee(base, depth + 1);
            const auto right = callee(member, depth + 1);
            if (!left.isEmpty() && !right.isEmpty() && left.size() + right.size() < 1024) {
                return left + "." + right;
            }
        }
        return {};
    }

    void invocation(TSNode node, qsizetype owner, qsizetype scope)
    {
        const auto type = typeOf(node);
        auto target = field(node, "function");
        QString spelling;
        QString reason;
        if (type == "call") {
            const auto receiver = field(node, "receiver");
            spelling = callee(field(node, "method"));
            if (spelling == "send" || spelling == "public_send" || spelling == "__send__") {
                reason = "dynamic";
            }
            if (!ts_node_is_null(receiver)) {
                if (typeOf(receiver) != "constant") {
                    reason = "dynamic";
                }
                const auto object = callee(receiver);
                spelling.prepend((object.isEmpty() ? QStringLiteral("(expression)") : object) + ".");
            }
        } else if (
            type == "member_call_expression" || type == "nullsafe_member_call_expression" ||
            type == "scoped_call_expression")
        {
            spelling = callee(field(node, "name"));
            const auto object = callee(field(node, "scope"));
            if (object.isEmpty() || spelling.isEmpty() || typeOf(field(node, "scope")) == "relative_scope") {
                reason = "dynamic";
            }
            if (!object.isEmpty()) {
                spelling.prepend(object + "::");
            }
        } else {
            if (type == "call_expression" && ts_node_is_null(target)) {
                target = firstNamed(node);
            } else if (type == "infix") {
                target = field(node, "operator");
            } else if (type == "apply") {
                for (int i = 0; i < MAX_DEPTH && typeOf(target) == "apply"; ++i) {
                    target = field(target, "function");
                }
            }
            spelling = callee(target);
            if (typeOf(target) == "navigation_expression" && hasToken(target, "?.")) {
                reason = "dynamic";
            }
        }
        if (spelling.isEmpty()) {
            spelling = "(expression)";
            reason = "indirect";
        }
        if (index.sites.size() == MAX_SITES || !index.charge(spelling.size())) {
            index.full = true;
            return;
        }
        index.sites.append({ owner, scope, spelling, sourceRange(node), reason });
    }

    void inspect(TSNode node, qsizetype owner, qsizetype scope, int depth, bool applied = false)
    {
        if (depth >= MAX_DEPTH) {
            walkIssue = QStringLiteral("Graph depth limit reached");
            return;
        }
        if (index.full || index.stop.requested()) {
            return;
        }
        const auto type = typeOf(node);
        if (index.includeTests &&
            ((type == "test_declaration" && index.language == "zig") || (type == "call" && index.language == "ruby")) &&
            testBody(node, scope, depth))
        {
            return;
        }
        if (GrammarRules::closure(type)) {
            return;
        }
        const auto it = definitions.constFind(node.id);
        if (it != definitions.cend()) {
            ++visited;
            // Namespace scopes restrict aliases, but their declarations are
            // still visible by qualified name across the selected files.
            auto& function = index.functions[it->id];
            function.declaredIn = owner < 0 ? -1 : scope;
            owner = it->id;
            scope = function.bodyScope = childScope(scope);
            index.scopes[scope].namePrefix = function.name.size() + 1;
            if (type == "function") {
                namesInPattern(field(node, "patterns"), scope, 0);
                const auto infix = firstNamed(node, "infix");
                namesInPattern(field(infix, "left_operand"), scope, 0);
                namesInPattern(field(infix, "right_operand"), scope, 0);
            } else {
                children(node, [&](TSNode child, std::string_view key) {
                    if (key == "parameters" || typeOf(child) == "parameters" ||
                        typeOf(child) == "function_value_parameters" || typeOf(child) == "parameter")
                    {
                        namesInPattern(child, scope, 0);
                    }
                    return !index.full && !index.stop.requested();
                });
            }
            if (!ts_node_eq(it->body, node)) {
                inspect(it->body, owner, scope, depth + 1);
                return;
            }
        } else if (
            type == "let_in" || type == "namespace_declaration" || type == "file_scoped_namespace_declaration" ||
            (owner >= 0 && type == "block" && index.language != "ruby"))
        {
            if (!index.charge(0)) {
                return;
            }
            scope = childScope(scope);
        } else if (type == "namespace_use_declaration" && !ts_node_is_null(field(node, "body"))) {
            const auto prefix = text(firstNamed(node, "namespace_name")).replace('\\', '.') + ".";
            children(field(node, "body"), [&](TSNode clause, std::string_view) {
                importBinding(clause, index.scopes[scope], prefix);
                return !index.full && !index.stop.requested();
            });
            return;
        } else if (
            owner >= 0 &&
            (type == "call" || type == "call_expression" || type == "invocation_expression" ||
             type == "function_call_expression" || type == "scoped_call_expression" ||
             type == "member_call_expression" || type == "nullsafe_member_call_expression" ||
             (type == "apply" && !applied) || (type == "infix" && !ts_node_is_null(field(node, "operator")))))
        {
            invocation(node, owner, scope);
        } else {
            auto& bindings = index.scopes[scope];
            importBinding(node, bindings);
            if (owner >= 0 &&
                (type == "variable_declarator" || type == "bind" || type == "property_declaration" ||
                 (type == "variable_declaration" && index.language == "kotlin")))
            {
                auto name = field(node, "name");
                if (index.language == "kotlin") {
                    name = firstNamed(node, "identifier");
                } else if (index.language == "swift") {
                    name = field(name, "bound_identifier");
                }
                bind(bindings, text(name));
            }
        }
        auto activeScope = scope;
        children(node, [&](TSNode child, std::string_view key) {
            if (ts_node_is_named(child) && !ts_node_is_extra(child) && !isComment(typeOf(child)) &&
                !(type == "function" && (key == "patterns" || typeOf(child) == "infix")))
            {
                // An unbraced PHP namespace applies to the following siblings
                // through the next namespace declaration.
                if (typeOf(child) == "namespace_definition") {
                    if (!index.charge(0)) {
                        return false;
                    }
                    activeScope = childScope(scope);
                }
                inspect(child, owner, activeScope, depth + 1, type == "apply" && key == "function");
            }
            return !index.full && !index.stop.requested();
        });
    }

    void namesInPattern(TSNode node, qsizetype scope, int depth)
    {
        if (depth >= MAX_DEPTH || ts_node_is_null(node)) {
            return;
        }
        const auto type = typeOf(node);
        if (type == "variable" || type == "identifier" || type == "simple_identifier") {
            bind(index.scopes[scope], text(node));
        } else if (type == "parameter" && index.language != "kotlin") {
            bind(index.scopes[scope], text(field(node, "name")));
        } else {
            children(node, [&](TSNode child, std::string_view key) {
                if (ts_node_is_named(child) && key != "type" && typeOf(child) != "user_type") {
                    namesInPattern(child, scope, depth + 1);
                }
                return !index.full && !index.stop.requested();
            });
        }
    }

    void walk(
        TSNode node,
        qsizetype owner,
        qsizetype scope,
        int depth,
        bool exported = false,
        qsizetype declarationScope = -1,
        bool conditional = false,
        TSNode pattern = TSNode {},
        bool classMember = false)
    {
        if (depth >= MAX_DEPTH) {
            walkIssue = QStringLiteral("Graph depth limit reached");
            return;
        }
        const auto type = typeOf(node);
        if (index.useHeaders) {
            inspect(node, owner, scope, depth);
            return;
        }
        if (index.includeTests && index.script && type == "call_expression" && testBody(node, scope, depth)) {
            return;
        }
        if (callable(type)) {
            const auto it = definitions.constFind(node.id);
            if (it != definitions.cend()) {
                ++visited;
                auto& function = index.functions[it->id];
                const auto declaredIn = declarationScope < 0 ? scope : declarationScope;
                auto& outer = index.scopes[declaredIn];
                const bool namespaceExport = outer.namespaceScope && exported;
                function.declaredIn = declaredIn == file.scope || namespaceExport ? -1 : declaredIn;
                function.internal |= index.script && (!exported || (namespaceExport && !outer.exported));
                if (index.language == "python" && !classMember) {
                    const auto name = function.name.mid(outer.namePrefix);
                    if (outer.pythonClasses.remove(name) && conditional) {
                        bind(outer, name);
                    }
                    auto imported = outer.imports.find(name);
                    if (imported != outer.imports.end()) {
                        if (conditional) {
                            imported->conditional = true;
                        } else {
                            outer.imports.erase(imported);
                        }
                    }
                }
                function.bodyScope = childScope(scope);
                index.scopes[function.bodyScope].namePrefix = function.name.size() + index.separator.size();
                if (index.script && scriptFunctionValue(type)) {
                    const auto self = text(field(node, "name"));
                    if (!self.isEmpty() && index.charge(self.size())) {
                        function.selfName = self;
                    }
                }
                const auto parameters = index.native ? it->parameters : field(node, "parameters");
                names(parameters, index.scopes[function.bodyScope]);
                names(field(node, "parameter"), index.scopes[function.bodyScope]);
                if (index.language == "go") {
                    names(field(node, "receiver"), index.scopes[function.bodyScope]);
                    const auto results = field(node, "result");
                    if (typeOf(results) == "parameter_list") {
                        names(results, index.scopes[function.bodyScope]);
                    }
                }
                walk(it->body, it->id, function.bodyScope, depth + 1);
            }
            return;
        }
        if (type == "class_definition" || type == "class_declaration" || type == "class_specifier" ||
            type == "struct_specifier")
        {
            if (index.language == "python" && !classMember) {
                const auto name = text(field(node, "name"));
                auto& outer = index.scopes[scope];
                if (conditional) {
                    bind(outer, name);
                } else if (!name.isEmpty() && index.charge(name.size())) {
                    outer.imports.remove(name);
                    outer.pythonClasses.insert(name);
                }
            }
            const auto body = field(node, "body");
            if (!ts_node_is_null(body)) {
                children(body, [&](TSNode item, std::string_view) {
                    const auto childType = typeOf(item);
                    if (childType == "decorated_definition" || childType == "template_declaration" ||
                        childType == "class_definition" || childType == "class_declaration" ||
                        childType == "class_specifier" || childType == "struct_specifier" ||
                        childType == "interface_declaration" || childType == "record_declaration" ||
                        childType == "enum_declaration" || childType.starts_with("preproc_") ||
                        childType == "friend_declaration" || definitions.contains(item.id))
                    {
                        walk(item, -1, scope, depth + 1, exported, -1, false, {}, true);
                    }
                    return !index.full && !index.stop.requested();
                });
            }
            return;
        }
        if (index.script && type == "export_statement") {
            if (scope == file.scope) {
                scriptExports(node);
            }
            // A named default declaration remains local under its own name.
            exported = !hasToken(node, "default");
        }
        if (index.script && type == "internal_module") {
            // Public members use qualified names. Private bindings stay in
            // this namespace declaration, even when another block reopens it.
            const auto body = field(node, "body");
            if (!ts_node_is_null(body) && index.charge(0)) {
                QString name;
                if (!simpleCallee(field(node, "name"), name, 0)) {
                    walkIssue = QStringLiteral("Cannot identify namespace");
                    return;
                }
                const auto inner = childScope(scope);
                auto& bindings = index.scopes[inner];
                bindings.namespaceScope = true;
                bindings.namePrefix += name.size() + 1;
                bindings.exported = exported && (scope == file.scope || index.scopes.at(scope).exported);
                children(body, [&](TSNode child, std::string_view) {
                    if (ts_node_is_named(child) && !ts_node_is_extra(child)) {
                        walk(child, owner, inner, depth + 1);
                    }
                    return !index.full && !index.stop.requested();
                });
            }
            return;
        }
        const bool comprehension = index.language == "python" &&
            (type == "list_comprehension" || type == "dictionary_comprehension" || type == "set_comprehension" ||
             type == "generator_expression");
        const bool scriptBlock = index.script &&
            (type == "statement_block" || type == "switch_body" || type == "catch_clause" || type == "for_statement" ||
             type == "for_in_statement");
        const bool goBlock = index.language == "go" &&
            (type == "for_statement" || type == "block" || type == "if_statement" ||
             type == "expression_switch_statement" || type == "type_switch_statement");
        const bool nativeBlock = index.native && owner >= 0 &&
            (type == "compound_statement" || type == "for_statement" || type == "for_range_loop" ||
             type == "if_statement" || type == "switch_statement" || type == "while_statement" ||
             type == "catch_clause");
        const bool rust = index.language == "rust";
        if (comprehension || scriptBlock || goBlock || nativeBlock ||
            (rust && (type == "block" || type == "match_arm")))
        {
            if (!index.charge(0)) {
                return;
            }
            scope = childScope(scope);
            if (rust) {
                names(type == "match_arm" ? field(node, "pattern") : pattern, index.scopes[scope]);
            }
        }
        const auto bindingScope = declarationScope < 0 ? scope : declarationScope;
        auto& bindings = index.scopes[bindingScope];
        if (type == "package_clause") {
            file.domain = directory(file.path) + text(firstNamed(node, "package_identifier"));
        } else if (type == "package_declaration") {
            children(node, [&](TSNode part, std::string_view) {
                if (typeOf(part) == "identifier" || typeOf(part) == "scoped_identifier") {
                    QString package;
                    if (simpleCallee(part, package, 0)) {
                        file.domain = package;
                    }
                    return false;
                }
                return !index.stop.requested();
            });
        } else if (index.language == "python" && (type == "import_from_statement" || type == "import_statement")) {
            pythonImport(node, bindings, conditional);
        } else if (index.script && type == "import_statement") {
            scriptImport(node, bindings);
        } else if (index.script && type == "for_in_statement" && hasToken(node, "var")) {
            names(field(node, "left"), index.scopes[varScope(scope, owner)]);
        } else if (index.language == "python" && type == "case_clause") {
            children(node, [&](TSNode child, std::string_view) {
                if (typeOf(child) == "case_pattern") {
                    pythonPattern(child, bindings);
                }
                return !index.full && !index.stop.requested();
            });
        } else if (
            type == "assignment" || type == "augmented_assignment" || type == "short_var_declaration" ||
            type == "assignment_expression" || type == "for_statement" || type == "for_in_statement" ||
            type == "for_in_clause" || type == "range_clause")
        {
            names(field(node, "left"), bindings);
        } else if (index.language == "python" && (type == "as_pattern" || type == "except_clause")) {
            names(field(node, "alias"), bindings);
        } else if (index.script && type == "catch_clause") {
            names(field(node, "parameter"), bindings);
        } else if (type == "let_declaration") {
            names(field(node, "pattern"), bindings);
        } else if (type == "var_spec") {
            children(node, [&](TSNode child, std::string_view key) {
                if (key == "name") {
                    names(child, bindings);
                }
                return !index.full && !index.stop.requested();
            });
        } else if (type == "variable_declarator" || type == "named_expression") {
            const auto value = typeOf(field(node, "value"));
            if (!scriptFunctionValue(value)) {
                names(field(node, "name"), bindings);
            }
        } else if (index.native && type == "catch_clause") {
            names(field(node, "parameters"), bindings);
        } else if (index.native && (type == "declaration" || type == "for_range_loop")) {
            children(node, [&](TSNode child, std::string_view key) {
                if (key == "declarator") {
                    names(child, bindings);
                }
                return !index.full && !index.stop.requested();
            });
        } else if (owner >= 0 && (type == "call" || type == "call_expression" || type == "method_invocation")) {
            call(node, owner, scope);
        }
        bool firstIterable = comprehension;
        conditional |= index.language == "python" &&
            (type == "if_statement" || type == "try_statement" || type == "for_statement" ||
             type == "while_statement" || type == "match_statement");
        children(node, [&](TSNode child, std::string_view key) {
            if (!index.full && !index.stop.requested() && ts_node_is_named(child) && !ts_node_is_extra(child)) {
                auto inner = scope;
                qsizetype declaredIn = -1;
                TSNode bodyPattern {};
                // Rust bindings are visible in the body, not the iterator,
                // initializer or else block.
                if (rust && type == "for_expression" && key == "body") {
                    bodyPattern = field(node, "pattern");
                } else if (
                    rust &&
                    ((type == "if_expression" && key == "consequence") ||
                     (type == "while_expression" && key == "body")))
                {
                    const auto condition = field(node, "condition");
                    if (typeOf(condition) == "let_condition") {
                        bodyPattern = field(condition, "pattern");
                    }
                } else if (firstIterable && typeOf(child) == "for_in_clause") {
                    // Python evaluates the first iterable in the enclosing
                    // scope, but binds the loop target in the comprehension.
                    inner = index.scopes.at(scope).parent;
                    declaredIn = scope;
                    firstIterable = false;
                } else if (type == "range_clause" && ts_node_eq(child, field(node, "right"))) {
                    // A range expression is evaluated before its loop variables bind.
                    inner = index.scopes.at(scope).parent;
                } else if (index.script && type == "variable_declaration") {
                    // var is function-scoped. Its initializer and captured
                    // names still see the surrounding lexical block.
                    declaredIn = varScope(scope, owner);
                } else if (type == "variable_declarator" && callable(typeOf(child))) {
                    declaredIn = bindingScope;
                }
                walk(child, owner, inner, depth + 1, exported, declaredIn, conditional, bodyPattern, classMember);
            }
            return !index.full && !index.stop.requested();
        });
    }
};

} // namespace

Index::Index(const QJsonObject& options, const SearchStop& observer) :
        arguments(options),
        stop(observer),
        language(options.value("language").toString()),
        native(language == "c" || language == "cpp"),
        script(scriptLanguage(language)),
        useHeaders(GrammarRules::handles(language)),
        includeTests(options.value("operation") == "tests" || options.value("impact").toBool()),
        separator(native || language == "rust" ? "::" : ".")
{
}

bool Index::charge(qsizetype characters)
{
    // Reserve space for each record even for empty or repeated spellings.
    const auto bytes = 192 + characters * 2;
    if (bytes > remaining) {
        full = true;
        return false;
    }
    remaining -= bytes;
    return true;
}

QString Index::collect(const QString& path, const QByteArray& source, TSNode root)
{
    if (!charge(2 * path.size())) {
        return {};
    }
    const auto domain = native || language == "java"               ? QString()
        : useHeaders && language != "zig" && language != "haskell" ? QStringLiteral(".")
        : script                                                   ? path
                                                                   : module(path);
    files.append({ path, domain, script ? stem(path) : QString(), scopes.size() });
    scopes.emplaceBack();
    return Collector(*this, source).run(root);
}

void Index::resolve()
{
    // A domain is a module, Java package, Go directory/package or native
    // linkage scope. A bare Python or script name never searches other files.
    using Key = std::pair<QString, QString>;
    using Candidates = QList<qsizetype>;
    QHash<Key, Candidates> symbols;
    QHash<Key, Candidates> rubySingletons;
    QHash<Key, Candidates> local;
    QHash<Key, Candidates> byStem;
    QHash<QString, Candidates> kotlinPaths;
    QHash<QString, const File*> scriptPaths, scriptStems;
    if (script) {
        for (const auto& file : std::as_const(files)) {
            scriptPaths.insert(file.path, &file);
            scriptStems.insert(file.scriptStem, scriptStems.contains(file.scriptStem) ? nullptr : &file);
        }
    }
    QHash<std::pair<qsizetype, QString>, Candidates> nested;
    for (qsizetype i = 0; i < functions.size() && !stop.requested(); ++i) {
        const auto& fn = functions.at(i);
        if (fn.synthetic) {
            continue;
        }
        const auto& file = files.at(fn.file);
        if (!fn.selfName.isEmpty()) {
            nested[{ fn.bodyScope, fn.selfName }].append(i);
        }
        if (fn.declaredIn >= 0) {
            // Strip the enclosing lexical scope. A local class still owns its methods.
            nested[{ fn.declaredIn, fn.name.mid(scopes.at(fn.declaredIn).namePrefix) }].append(i);
        } else if (language == "ruby" && fn.singleton) {
            rubySingletons[{ file.domain, fn.name }].append(i);
        } else if (fn.internal) {
            local[{ file.path, fn.name }].append(i);
        } else {
            symbols[{ file.domain, fn.name }].append(i);
            if (script) {
                byStem[{ file.scriptStem, fn.name }].append(i);
            } else if (language == "kotlin") {
                // An imported path can contain both a package and an object.
                // Keep all matching declarations in a shared candidate list.
                const auto path = file.domain == "." ? fn.name : file.domain + "." + fn.name;
                kotlinPaths[path].append(i);
            }
        }
    }
    for (auto& site : sites) {
        if (stop.requested()) {
            return;
        }
        if (!site.reason.isEmpty()) {
            continue;
        }
        const auto& caller = functions.at(site.caller);
        const auto& file = files.at(caller.file);
        auto spelling = site.lookupName();
        if (language == "php") {
            spelling.replace("::", ".").replace('\\', '.');
        }
        const auto head = spelling.section(separator, 0, 0);
        const bool dotted = spelling.contains('.');
        const bool classCall = dotted || (language == "ruby" && caller.singleton);
        const auto lookup = [&](const QString& domain, const QString& name) {
            if (language == "ruby" && classCall) {
                site.candidates = rubySingletons.value({ domain, name });
                return;
            }
            if (native || (script && domain == file.domain)) {
                site.candidates = local.value({ file.path, name });
            }
            if (site.candidates.isEmpty()) {
                site.candidates = symbols.value({ domain, name });
            }
            if (language == "kotlin" && site.candidates.isEmpty() && name.contains('.')) {
                const auto split = name.lastIndexOf('.');
                site.candidates = symbols.value({ domain, name.left(split) + ".companion" + name.mid(split) });
            }
        };
        for (auto id = site.scope;; id = scopes.at(id).parent) {
            const auto& bindings = scopes.at(id);
            if ((language != "java" || dotted) && bindings.shadowed.value(head, UINT32_MAX) <= site.range.start_byte) {
                site.reason = dotted ? "dynamic" : "shadowed";
                break;
            }
            // A Python class binds the entire prefix, including earlier dotted imports.
            // Keep explicit class method paths available in the declaring scope.
            if (language == "python" && bindings.pythonClasses.contains(head)) {
                if (!dotted) {
                    site.reason = "shadowed";
                } else if (id == file.scope) {
                    lookup(file.domain, spelling);
                } else {
                    site.candidates = nested.value({ id, spelling });
                }
                break;
            }
            if (id != file.scope) {
                if (!bindings.imports.contains(head)) {
                    site.candidates = nested.value({ id, spelling });
                    if (bindings.namespaceScope && site.candidates.isEmpty()) {
                        lookup(file.domain, caller.name.left(bindings.namePrefix) + spelling);
                    }
                }
                if (!site.candidates.isEmpty()) {
                    break;
                }
                if (bindings.imports.isEmpty()) {
                    continue;
                }
            }
            auto imported = bindings.imports.constFind(head);
            auto prefixLength = head.size();
            if (dotted && (language == "python" || language == "haskell") && !bindings.imports.isEmpty()) {
                auto prefix = spelling;
                for (int depth = 0; depth < MAX_DEPTH && prefix.contains('.'); ++depth) {
                    prefix.truncate(prefix.lastIndexOf('.'));
                    imported = bindings.imports.constFind(prefix);
                    if (imported != bindings.imports.cend()) {
                        prefixLength = prefix.size();
                        break;
                    }
                }
            }
            if (imported != bindings.imports.cend()) {
                // A conditional rebinding can leave either the import or a
                // same-scope definition active after the module has loaded.
                if (imported->conditional &&
                    (id == file.scope ? symbols.contains({ file.domain, head }) : nested.contains({ id, head })))
                {
                    site.reason = "shadowed";
                    break;
                }
                auto name = imported->name + spelling.mid(prefixLength);
                if (name.startsWith('.')) {
                    name.remove(0, 1);
                }
                if (language == "kotlin") {
                    site.candidates = kotlinPaths.value(name);
                    if (site.candidates.isEmpty() && name.contains('.')) {
                        site.candidates = kotlinPaths.value(name.insert(name.lastIndexOf('.'), ".companion"));
                    }
                } else if (script) {
                    const auto* moduleFile = imported->inferExtension ? scriptStems.value(imported->domain)
                                                                      : scriptPaths.value(imported->domain);
                    if (moduleFile) {
                        const auto alias = moduleFile->exports.constFind(imported->name);
                        if (alias != moduleFile->exports.cend()) {
                            name = *alias + spelling.mid(prefixLength);
                            site.candidates = local.value({ moduleFile->path, name });
                        }
                        if (site.candidates.isEmpty()) {
                            site.candidates = symbols.value({ moduleFile->path, name });
                        }
                    } else if (imported->inferExtension && scriptStems.contains(imported->domain)) {
                        // A single exported symbol cannot disambiguate multiple modules.
                        site.candidates = byStem.value({ imported->domain, name });
                        if (site.candidates.size() < 2) {
                            site.candidates.clear();
                            site.reason = "dynamic";
                        }
                    }
                } else {
                    lookup(imported->domain, name);
                }
                // "from pkg import sub" can name a submodule rather than a class.
                if (language == "python" && site.candidates.isEmpty() && !imported->name.isEmpty() && dotted) {
                    const auto submodule = imported->domain + "/" + imported->name;
                    lookup(submodule, spelling.mid(prefixLength + 1));
                }
            } else if (id != file.scope) {
                continue;
            } else if (spelling.startsWith("::")) {
                lookup(file.domain, spelling.mid(2));
            } else if (language == "rust" && spelling.startsWith("crate::")) {
                lookup(file.domain, spelling.mid(7));
            } else {
                if (native || language == "java" || language == "rust" || useHeaders) {
                    auto prefix = caller.name;
                    for (int depth = 0; depth < MAX_DEPTH && prefix.contains(separator); ++depth) {
                        prefix.truncate(prefix.lastIndexOf(separator));
                        const auto qualified = prefix + separator + spelling;
                        if (native && fields.contains(qualified)) {
                            site.reason = "shadowed";
                            break;
                        }
                        // PHP f() does not call a method. A qualified static call
                        // is handled above or by the enclosing namespace.
                        if (language == "php" && !dotted && prefix == caller.name.section('.', 0, -2) &&
                            (caller.instanceOnly || caller.singleton))
                        {
                            continue;
                        }
                        lookup(file.domain, qualified);
                        if (!site.candidates.isEmpty()) {
                            break;
                        }
                    }
                }
                if (site.candidates.isEmpty() && site.reason.isEmpty()) {
                    lookup(file.domain, spelling);
                }
                if (language == "rust" && site.candidates.isEmpty() && spelling.contains("::")) {
                    lookup(directory(file.path) + head, spelling.section("::", 1));
                }
            }
            break;
        }
        if (site.candidates.size() > 1) {
            site.reason = "multipleDefinitions";
        } else if (site.candidates.size() == 1) {
            const auto& target = functions.at(site.candidates.first());
            if (target.dynamic || (target.instanceOnly && (classCall || language == "php")) ||
                (target.singleton && !classCall))
            {
                site.candidates.clear();
                site.reason = "dynamic";
            }
        } else if (site.reason.isEmpty()) {
            site.reason = dotted ? "dynamic" : "notFound";
        }
    }
}

} // namespace treemcp::Graph
