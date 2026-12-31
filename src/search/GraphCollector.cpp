#include "GraphCollector.hpp"

#include "FileSkeleton.hpp"
#include "GrammarRules.hpp"
#include "Matches.hpp"
#include "ModulePaths.hpp"
#include "Syntax.hpp"
#include "TestDiscovery.hpp"

#include <utility>

namespace treemcp::Graph {

using namespace Syntax;
using namespace ModulePaths;

constexpr qsizetype MAX_FUNCTIONS = 16384;
constexpr qsizetype MAX_SITES = 65536;

// An unnamed namespace introduces an implicit using directive in its parent.
// Keep the original qualified name for selectors and evidence.
static bool addNamespaceAliases(Index& index, const Declaration& declaration, Bindings* variables = nullptr)
{
    const auto scopes = declaration.unnamedNamespaces;
    if (scopes.empty()) {
        return true;
    }
    constexpr auto PREFIX = QStringView(u"(anonymous)::");
    auto alias = declaration.qualified;
    for (auto it = scopes.rbegin(); it != scopes.rend(); ++it) {
        if (*it >= alias.size() || !QStringView(alias).sliced(*it).startsWith(PREFIX)) {
            break;
        }
        alias.remove(*it, PREFIX.size());
        if (!index.charge(alias.size())) {
            return false;
        }
        if (variables) {
            variables->shadowed.insert(alias, declaration.identifier.start_byte);
        } else {
            index.namespaceAliases.append({ index.functions.size() - 1, alias });
        }
    }
    return true;
}

QString Collector::run(TSNode root)
{
    const auto issue =
        visitDeclarations(root, source, index.arguments, index.stop, [&](const Declaration& declaration) {
            const auto& name = declaration.qualified;
            if (declaration.kind == "variable" && index.language == "cpp") {
                // Namespace blocks can reopen. Use the outline's full name
                // instead of leaking an unqualified binding into the file.
                auto& variables = index.scopes[file.scope];
                bind(variables, name, {}, declaration.identifier.start_byte);
                return !index.full && addNamespaceAliases(index, declaration, &variables);
            }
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
            const auto localOffset = declaration.localOffset();
            const bool keepSpelling = name.size() - localOffset != declaration.name.size();
            const auto characters = name.size() + (keepSpelling ? declaration.name.size() : 0);
            if (index.functions.size() == MAX_FUNCTIONS || !index.charge(characters)) {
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
                        fixed |= typeOf(token) == "static" || typeOf(token) == "private" || typeOf(token) == "final";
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
                                     localOffset,
                                     declaration.range,
                                     dynamic,
                                     internal || name.contains("(anonymous)") });
            auto& function = index.functions.last();
            if (keepSpelling) {
                function.originalLocal = declaration.name;
            }
            if (index.includeTests) {
                function.testKind = TestDiscovery::classify(declaration, index.language, file.path, source, index.stop);
            }
            function.instanceOnly = (index.language == "ruby" && typeOf(node) == "method" && member) ||
                (index.language == "php" && member && !fixed);
            function.singleton = typeOf(node) == "singleton_method" || (index.language == "php" && member && fixed);
            return addNamespaceAliases(index, declaration);
        });
    if (!index.full) {
        walk(root, { -1, file.scope, 0 });
        if (!index.full && !index.stop.requested() && visited != definitions.size() && walkIssue.isEmpty()) {
            walkIssue = QStringLiteral("Could not inspect every indexed function body");
        }
    }
    return issue.isEmpty() ? walkIssue : issue;
}

// Anonymous framework callbacks and Zig blocks can own sites, but they
// do not introduce callable names in the module's symbol table.
bool Collector::testBody(TSNode node, qsizetype scope, int depth)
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
            Function { index.files.size() - 1, callback.name, 0, sourceRange(node), false, true });
        fn.synthetic = true;
        fn.testKind = zig ? "block" : "callback";
        fn.bodyScope = inner;
    }
    names(callback.parameters, index.scopes[inner]);
    walk(callback.body, { owner, inner, depth + 1 });
    return true;
}

qsizetype Collector::childScope(qsizetype parent)
{
    auto& scope = index.scopes.emplaceBack();
    scope.parent = parent;
    scope.namePrefix = index.scopes.at(parent).namePrefix;
    return index.scopes.size() - 1;
}

QString Collector::text(TSNode node)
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

// Avoid returning the body of an immediately invoked lambda, arguments
// in a computed receiver, or arbitrary expressions inside a subscript.
bool Collector::simpleCallee(TSNode node, QString& spelling, int depth)
{
    if (ts_node_is_null(node)) {
        return false;
    }
    const auto type = typeOf(node);
    if (isComment(type)) {
        return true;
    }
    if (!ts_node_is_named(node) || type == "identifier" || type == "property_identifier" ||
        type == "private_property_identifier" || type == "field_identifier" || type == "namespace_identifier" ||
        type == "type_identifier" || type == "this" || type == "self" || type == "crate" || type == "super")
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

QString Collector::spellingOf(TSNode node)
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
    if (typeOf(last) == "identifier" || typeOf(last) == "property_identifier" || typeOf(last) == "field_identifier" ||
        typeOf(last) == "private_property_identifier")
    {
        return QStringLiteral("(expression).") + text(last);
    }
    return QStringLiteral("(expression)");
}

void Collector::call(TSNode node, qsizetype owner, qsizetype scope)
{
    const bool java = typeOf(node) == "method_invocation";
    auto function = field(node, java ? "name" : "function");
    // Rust's turbofish wraps the callee. Type arguments are not part of its lookup name.
    if (typeOf(function) == "generic_function") {
        function = field(function, "function");
    }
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
        type != "identifier" && type != "qualified_identifier" && type != "scoped_identifier" && type != "attribute" &&
        type != "member_expression")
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

// Return only simple names and qualified paths. Never copy the
// contents of a computed receiver, lambda, subscript or argument.
QString Collector::callee(TSNode node, int depth)
{
    const auto type = typeOf(node);
    if (depth >= MAX_DEPTH || ts_node_is_null(node) || index.stop.requested()) {
        return {};
    }
    if (type == "identifier" || type == "simple_identifier" || type == "variable" || type == "operator" ||
        type == "name" || type == "constant" || type == "self" || type == "relative_scope" || type == "qualified" ||
        type == "qualified_name" || type == "relative_name")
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

void Collector::invocation(TSNode node, qsizetype owner, qsizetype scope)
{
    if (phpCallableReference(node)) {
        return;
    }
    const auto type = typeOf(node);
    auto target = field(node, "function");
    QString spelling;
    QString reason;
    int parentheses = 0;
    if (type == "call") {
        const auto receiver = field(node, "receiver");
        spelling = callee(field(node, "method"));
        if (spelling == "send" || spelling == "public_send" || spelling == "__send__") {
            reason = "dynamic";
        }
        if (!ts_node_is_null(receiver)) {
            const bool qualified = typeOf(receiver) == "scope_resolution";
            const auto object =
                qualified ? GrammarRules::qualifiedName(receiver, source, 1024, index.stop) : callee(receiver);
            if ((typeOf(receiver) != "constant" && !qualified) || object.isEmpty()) {
                reason = "dynamic";
            }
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
        auto inner = target;
        while (parentheses < MAX_DEPTH &&
               (typeOf(inner) == "parenthesized_expression" ||
                (index.language == "swift" && typeOf(inner) == "tuple_expression") ||
                (index.language == "haskell" && typeOf(inner) == "parens")))
        {
            if (!ts_node_is_null(namedChild(inner, 1)) || hasToken(inner, ",")) {
                break;
            }
            inner = firstNamed(inner);
            ++parentheses;
        }
        if (parentheses &&
            (typeOf(inner) == "identifier" || typeOf(inner) == "simple_identifier" || typeOf(inner) == "variable"))
        {
            spelling = QString(parentheses, '(') + text(inner) + QString(parentheses, ')');
        } else {
            parentheses = 0;
            spelling = callee(target);
        }
        if (spelling.isEmpty() &&
            (typeOf(target) == "navigation_expression" || typeOf(target) == "member_access_expression"))
        {
            const auto member = callee(namedChild(target, 1));
            if (!member.isEmpty()) {
                spelling = "(expression)." + member;
                reason = "dynamic";
            }
        }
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
    index.sites.append({ owner, scope, spelling, sourceRange(node), reason, parentheses });
}

void Collector::inspect(TSNode node, qsizetype owner, qsizetype scope, int depth, bool applied)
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
        if (index.language == "ruby") {
            // An empty method has no body node. Its defaults are not call sites.
            return;
        }
    } else if (
        type == "let_in" || type == "namespace_declaration" || type == "file_scoped_namespace_declaration" ||
        (index.language == "zig" && GrammarRules::zigContainer(type)) ||
        (owner >= 0 &&
         ((type == "block" && index.language != "ruby") || type == "alternative" || type == "for_statement" ||
          type == "foreach_statement" || (index.language == "swift" && type == "statements"))))
    {
        if (!index.charge(0)) {
            return;
        }
        scope = childScope(scope);
        if (type == "alternative") {
            namesInPattern(field(node, "pattern"), scope, 0);
            namesInPattern(field(node, "patterns"), scope, 0);
        } else if (type == "foreach_statement") {
            const auto body = field(node, "body");
            if (!ts_node_is_null(body)) {
                names(field(node, "left"), index.scopes[scope], ts_node_start_byte(body));
            }
        }
    } else if (type == "companion_object") {
        kotlinCompanion(node);
    } else if (type == "namespace_use_declaration") {
        phpImports(node, scope);
        return;
    } else if (
        owner >= 0 &&
        (type == "call" || type == "call_expression" || type == "invocation_expression" ||
         type == "function_call_expression" || type == "scoped_call_expression" || type == "member_call_expression" ||
         type == "nullsafe_member_call_expression" ||
         (type == "apply" && !applied && !ts_node_is_null(field(node, "function"))) ||
         (type == "infix" && !ts_node_is_null(field(node, "operator")))))
    {
        invocation(node, owner, scope);
    } else {
        auto& bindings = index.scopes[scope];
        importBinding(node, bindings);
        if (owner >= 0 && index.language == "swift" && type == "property_declaration") {
            children(node, [&](TSNode child, std::string_view key) {
                if (key == "name") {
                    bind(bindings, text(field(child, "bound_identifier")));
                }
                return !index.full && !index.stop.requested();
            });
        } else if (
            owner >= 0 &&
            (type == "variable_declarator" || type == "bind" || type == "property_declaration" ||
             (type == "variable_declaration" && index.language == "kotlin")))
        {
            auto name = field(node, "name");
            if (index.language == "kotlin") {
                name = firstNamed(node, "identifier");
            }
            bind(bindings, text(name));
        }
    }
    auto activeScope = scope;
    bool iterable = false;
    bool swiftBranch =
        index.language == "swift" && (type == "if_statement" || type == "while_statement" || type == "for_statement");
    children(node, [&](TSNode child, std::string_view key) {
        if (owner >= 0 && type == "for_statement" && index.language == "kotlin") {
            if (typeOf(child) == "in") {
                iterable = true;
            } else if (typeOf(child) == ")") {
                iterable = false;
            }
        }
        if (swiftBranch && typeOf(child) == "else") {
            swiftBranch = false;
        }
        if (ts_node_is_named(child) && !ts_node_is_extra(child) && !isComment(typeOf(child)) &&
            !(type == "function" && (key == "patterns" || typeOf(child) == "infix")) &&
            !(type == "alternative" && (key == "pattern" || key == "patterns")))
        {
            // An unbraced PHP namespace applies to the following siblings
            // through the next namespace declaration.
            if (typeOf(child) == "namespace_definition") {
                const auto name = phpKey(phpName(text(field(child, "name"))));
                if (!index.charge(name.size())) {
                    return false;
                }
                activeScope = childScope(scope);
                index.phpNamespaces[activeScope].prefix = name.isEmpty() ? QString() : name + ".";
            }
            auto nextScope = iterable ? index.scopes.at(scope).parent : activeScope;
            if (swiftBranch && typeOf(child) == "statements") {
                swiftBranch = false;
                const auto pattern = type == "for_statement" ? field(node, "item") : node;
                const auto name = field(pattern, "bound_identifier");
                if (!ts_node_is_null(name) && index.charge(0)) {
                    nextScope = childScope(scope);
                    bind(index.scopes[nextScope], text(name));
                }
            }
            inspect(child, owner, nextScope, depth + 1, type == "apply" && key == "function");
        }
        return !index.full && !index.stop.requested();
    });
}

void Collector::walkFunction(TSNode node, const WalkContext& context)
{
    const auto it = definitions.constFind(node.id);
    if (it == definitions.cend()) {
        return;
    }
    ++visited;
    auto& function = index.functions[it->id];
    const auto declaredIn = context.bindingScope();
    auto& outer = index.scopes[declaredIn];
    const bool namespaceExport = outer.namespaceScope && context.exported;
    function.declaredIn = declaredIn == file.scope || namespaceExport ? -1 : declaredIn;
    function.rustModuleLength = context.rustModuleLength;
    function.internal |= index.script && (!context.exported || (namespaceExport && !outer.exported));
    if (index.language == "python" && !context.classMember) {
        bindPython(
            declaredIn,
            function.name.mid(outer.namePrefix),
            { PythonKind::Function, ts_node_end_byte(node), context.conditional });
    }
    function.bodyScope = childScope(context.scope);
    index.scopes[function.bodyScope].namePrefix = function.name.size() + index.separator.size();
    if (index.script && scriptFunctionValue(typeOf(node))) {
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

    WalkContext body { it->id, function.bodyScope, context.depth + 1 };
    body.rustModuleLength = context.rustModuleLength;
    walk(it->body, body);
}

static bool isClass(std::string_view type)
{
    return type == "class_definition" || type == "class_declaration" || type == "class_specifier" ||
        type == "struct_specifier";
}

void Collector::walkClass(TSNode node, const WalkContext& context)
{
    if (index.language == "python" && !context.classMember) {
        const auto name = text(field(node, "name"));
        bindPython(context.scope, name, { PythonKind::Class, ts_node_end_byte(node), context.conditional });
    } else if (index.script && context.owner >= 0) {
        const auto name = text(field(node, "name"));
        if (!name.isEmpty() && index.charge(name.size())) {
            index.scopes[context.scope].localClasses.insert(name);
        }
    }
    const auto body = field(node, "body");
    if (!ts_node_is_null(body)) {
        WalkContext member { -1, context.scope, context.depth + 1 };
        member.classMember = true;
        member.exported = context.exported;
        if (index.language == "java") {
            if (!index.charge(0)) {
                return;
            }
            // Fields shadow receiver names throughout the class. Methods still
            // belong to the original package or local declaration scope.
            member.declarationScope = context.bindingScope();
            member.scope = childScope(context.scope);
        }
        children(body, [&](TSNode item, std::string_view) {
            const auto childType = typeOf(item);
            if (index.language == "java" && childType == "field_declaration") {
                children(item, [&](TSNode child, std::string_view key) {
                    if (key == "declarator") {
                        names(field(child, "name"), index.scopes[member.scope]);
                    }
                    return !index.full && !index.stop.requested();
                });
            }
            if ((index.language == "python" && ts_node_is_named(item)) || childType == "decorated_definition" ||
                childType == "template_declaration" || isClass(childType) || childType == "interface_declaration" ||
                childType == "record_declaration" || childType == "enum_declaration" ||
                childType.starts_with("preproc_") || childType == "friend_declaration" || definitions.contains(item.id))
            {
                walk(item, member);
            }
            return !index.full && !index.stop.requested();
        });
    }
}

void Collector::walkNamespace(TSNode node, const WalkContext& context)
{
    // Public members use qualified names. Private bindings stay in
    // this namespace declaration, even when another block reopens it.
    const auto body = field(node, "body");
    if (!ts_node_is_null(body) && index.charge(0)) {
        QString name;
        if (!simpleCallee(field(node, "name"), name, 0)) {
            walkIssue = QStringLiteral("Cannot identify namespace");
            return;
        }
        const auto inner = childScope(context.scope);
        auto& bindings = index.scopes[inner];
        bindings.namespaceScope = true;
        bindings.namePrefix += name.size() + 1;
        bindings.exported =
            context.exported && (context.scope == file.scope || index.scopes.at(context.scope).exported);
        children(body, [&](TSNode child, std::string_view) {
            if (ts_node_is_named(child) && !ts_node_is_extra(child)) {
                walk(child, { context.owner, inner, context.depth + 1 });
            }
            return !index.full && !index.stop.requested();
        });
    }
}

bool Collector::opensBlock(std::string_view type, qsizetype owner) const
{
    const bool scriptBlock = index.script &&
        (type == "statement_block" || type == "switch_body" || type == "catch_clause" || type == "for_statement" ||
         type == "for_in_statement");
    const bool goBlock = index.language == "go" &&
        (type == "for_statement" || type == "block" || type == "if_statement" ||
         type == "expression_switch_statement" || type == "type_switch_statement" || type == "expression_case" ||
         type == "type_case" || type == "default_case" || type == "communication_case");
    const bool javaBlock = index.language == "java" &&
        (type == "block" || type == "for_statement" || type == "enhanced_for_statement" || type == "catch_clause");
    const bool nativeBlock = index.native && owner >= 0 &&
        (type == "compound_statement" || type == "for_statement" || type == "for_range_loop" ||
         type == "if_statement" || type == "switch_statement" || type == "while_statement" || type == "catch_clause");

    return scriptBlock || goBlock || nativeBlock || javaBlock ||
        (index.language == "rust" && (type == "block" || type == "match_arm"));
}

static TSNode rustBodyPattern(TSNode node, std::string_view key)
{
    const auto type = typeOf(node);
    // Loop and conditional patterns bind only in the successful body.
    if (type == "for_expression" && key == "body") {
        return field(node, "pattern");
    }
    if ((type == "if_expression" && key == "consequence") || (type == "while_expression" && key == "body")) {
        const auto condition = field(node, "condition");
        if (typeOf(condition) == "let_condition") {
            return field(condition, "pattern");
        }
    }
    return {};
}

void Collector::walkChildren(TSNode node, WalkContext context, bool firstIterable)
{
    const auto type = typeOf(node);
    context.conditional |= index.language == "python" &&
        (type == "if_statement" || type == "try_statement" || type == "for_statement" || type == "while_statement" ||
         type == "match_statement");
    ++context.depth;
    qsizetype successScope = -1;
    children(node, [&](TSNode child, std::string_view key) {
        if (index.full || index.stop.requested()) {
            return false;
        }
        if (!ts_node_is_named(child) || ts_node_is_extra(child)) {
            return true;
        }
        auto next = context;
        next.declarationScope = -1;
        next.pattern = {};
        // Resource declarations and successful pattern matches are visible
        // to the body, but not to catch, finally or else branches.
        if (successScope >= 0 && (key == "body" || key == "consequence")) {
            next.scope = successScope;
        } else if (type == "try_with_resources_statement" && key == "resources") {
            if (!index.charge(0)) {
                return false;
            }
            next.scope = successScope = childScope(context.scope);
        } else if (index.language == "java" && type == "if_statement" && key == "condition") {
            auto condition = child;
            for (int depth = 0; depth < MAX_DEPTH && typeOf(condition) == "parenthesized_expression"; ++depth) {
                condition = firstNamed(condition);
            }
            if (typeOf(condition) == "instanceof_expression" && !ts_node_is_null(field(condition, "name"))) {
                if (!index.charge(0)) {
                    return false;
                }
                successScope = childScope(context.scope);
                names(field(condition, "name"), index.scopes[successScope]);
            }
        } else if (index.language == "rust" && key == "condition" && typeOf(child) == "let_chain") {
            if (!index.charge(0)) {
                return false;
            }
            next.scope = successScope = childScope(context.scope);
        } else if (index.language == "rust") {
            next.pattern = rustBodyPattern(node, key);
            if (type == "let_chain" && typeOf(child) == "let_condition") {
                names(field(child, "pattern"), index.scopes[context.scope], ts_node_end_byte(child));
            }
        } else if (firstIterable && typeOf(child) == "for_in_clause") {
            // Python evaluates the first iterable in the enclosing
            // scope, but binds the loop target in the comprehension.
            next.scope = index.scopes.at(context.scope).parent;
            next.declarationScope = context.scope;
            firstIterable = false;
        } else if (type == "range_clause" && ts_node_eq(child, field(node, "right"))) {
            // A range expression is evaluated before its loop variables bind.
            next.scope = index.scopes.at(context.scope).parent;
        } else if (index.script && type == "variable_declaration") {
            // var is function-scoped. Its initializer and captured
            // names still see the surrounding lexical block.
            next.declarationScope = varScope(context.scope, context.owner);
        } else if (
            index.script && (type == "variable_declarator" || scriptWrapper(type)) &&
            (scriptFunctionValue(typeOf(child)) || scriptWrapper(typeOf(child))))
        {
            next.declarationScope = context.bindingScope();
        }

        walk(child, next);
        return !index.full && !index.stop.requested();
    });
}

void Collector::walk(TSNode node, WalkContext context)
{
    const auto type = typeOf(node);
    if (context.depth >= MAX_DEPTH) {
        walkIssue = QStringLiteral("Graph depth limit reached");
        return;
    }
    if (index.useHeaders) {
        inspect(node, context.owner, context.scope, context.depth);
        return;
    }
    if (index.includeTests && index.script && type == "call_expression" && testBody(node, context.scope, context.depth))
    {
        return;
    }
    if (callable(type) || (type == "field_declaration" && definitions.contains(node.id))) {
        walkFunction(node, context);
        return;
    }
    if (isClass(type)) {
        walkClass(node, context);
        return;
    }
    if (context.classMember && index.language == "python") {
        // Follow the same compound statements as the outline, without
        // introducing class attributes into the enclosing lexical scope.
        if (type == "decorated_definition" || type == "block" || type.ends_with("_statement") ||
            type.ends_with("_clause"))
        {
            walkChildren(node, context, false);
        }
        return;
    }
    if (index.language == "rust" && type == "mod_item") {
        context.rustModuleLength += text(field(node, "name")).size() + 2;
    }
    if (index.script && type == "internal_module") {
        walkNamespace(node, context);
        return;
    }
    if (index.script && type == "export_statement") {
        if (context.scope == file.scope) {
            scriptExports(node);
        }
        // A named default declaration remains local under its own name.
        context.exported = !hasToken(node, "default");
    }
    const bool comprehension = index.language == "python" &&
        (type == "list_comprehension" || type == "dictionary_comprehension" || type == "set_comprehension" ||
         type == "generator_expression");

    if (comprehension || opensBlock(type, context.owner)) {
        if (!index.charge(0)) {
            return;
        }
        context.scope = childScope(context.scope);
        if (index.language == "rust") {
            names(type == "match_arm" ? field(node, "pattern") : context.pattern, index.scopes[context.scope]);
        }
    }
    if (context.owner >= 0 && (type == "call" || type == "call_expression" || type == "method_invocation")) {
        call(node, context.owner, context.scope);
    } else {
        recordBindings(node, context);
    }
    walkChildren(node, context, comprehension);
}

} // namespace treemcp::Graph
