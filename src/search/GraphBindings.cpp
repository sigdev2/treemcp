#include "GraphCollector.hpp"

#include "GrammarRules.hpp"
#include "ModulePaths.hpp"
#include "Syntax.hpp"

namespace treemcp::Graph {

using namespace Syntax;
using namespace ModulePaths;

void Collector::bind(Bindings& scope, const QString& name, const Target& target, uint32_t start)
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

void Collector::pythonImport(TSNode node, Bindings& bindings, bool conditional)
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
            if (!path) {
                // An out-of-project import still binds its local spelling.
                bind(bindings, local);
            } else if (from && path->isEmpty() && typeOf(field(node, "module_name")) == "relative_import") {
                bind(bindings, local, { name, {}, false, conditional });
            } else if (from) {
                bind(bindings, local, { *path, name, false, conditional });
            } else {
                bind(bindings, local, { QString(name).replace('.', '/'), {}, false, conditional });
            }
        }
        return !index.full && !index.stop.requested();
    });
}

void Collector::scriptExports(TSNode node)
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

void Collector::scriptImport(TSNode node, Bindings& bindings)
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

qsizetype Collector::varScope(qsizetype scope, qsizetype owner) const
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
void Collector::pythonPattern(TSNode node, Bindings& bindings, int depth)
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

uint32_t Collector::visibleAfterInitializer(TSNode declaration, qsizetype scope) const
{
    const auto type = typeOf(declaration);
    if ((index.language == "rust" && type == "let_declaration") ||
        (index.language == "go" && scope != file.scope && (type == "short_var_declaration" || type == "var_spec")))
    {
        return ts_node_end_byte(declaration);
    }
    return 0;
}

void Collector::names(TSNode node, Bindings& bindings, uint32_t visibleFrom, int depth)
{
    if (ts_node_is_null(node) || index.full || index.stop.requested()) {
        return;
    }
    if (depth >= MAX_DEPTH) {
        walkIssue = QStringLiteral("Graph depth limit reached");
        return;
    }
    const auto type = typeOf(node);
    if (type == "identifier" || type == "shorthand_property_identifier_pattern" || type == "shorthand_field_identifier")
    {
        bind(bindings, text(node), {}, index.native ? ts_node_start_byte(node) : visibleFrom);
    } else if (type == "pair_pattern") {
        names(field(node, "value"), bindings, visibleFrom, depth + 1);
    } else if (type == "assignment_pattern" || type == "object_assignment_pattern") {
        names(field(node, "left"), bindings, visibleFrom, depth + 1);
    } else if (
        type != "attribute" && type != "subscript" && type != "field_expression" && type != "member_expression" &&
        type != "type" && type != "function_declarator")
    {
        children(node, [&](TSNode child, std::string_view key) {
            if (ts_node_is_named(child) && key != "type" && key != "value" && key != "default_value" &&
                key != "condition")
            {
                names(child, bindings, visibleFrom, depth + 1);
            }
            return !index.full && !index.stop.requested();
        });
    } else if (type == "function_declarator") {
        const auto inner = field(node, "declarator");
        if (typeOf(inner) != "identifier") {
            names(inner, bindings, visibleFrom, depth + 1);
        }
    }
}

void Collector::importBinding(TSNode node, Bindings& bindings, const QString& group)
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
        const auto imported = GrammarRules::importName(index.language, firstNamed(node, "builtin_function"), source);
        auto path = text(imported);
        if (path.startsWith('"') && path.endsWith(".zig\"")) {
            auto target = module(relative(file.path, path.mid(1, path.size() - 2)));
            bind(bindings, name, { target, {} });
        } else if (GrammarRules::header(index.language, node, source).kind == "variable") {
            bind(bindings, name);
        }
    }
}

void Collector::namesInPattern(TSNode node, qsizetype scope, int depth)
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

void Collector::bindPythonFunction(Bindings& outer, const QString& name, bool conditional)
{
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

void Collector::recordBindings(TSNode node, const WalkContext& context)
{
    const auto type = typeOf(node);
    const auto bindingScope = context.bindingScope();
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
        pythonImport(node, bindings, context.conditional);
    } else if (index.script && type == "import_statement") {
        scriptImport(node, bindings);
    } else if (index.script && type == "for_in_statement" && hasToken(node, "var")) {
        names(field(node, "left"), index.scopes[varScope(context.scope, context.owner)]);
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
        names(field(node, "left"), bindings, visibleAfterInitializer(node, bindingScope));
    } else if (index.language == "python" && (type == "as_pattern" || type == "except_clause")) {
        names(field(node, "alias"), bindings);
    } else if (index.script && type == "catch_clause") {
        names(field(node, "parameter"), bindings);
    } else if (type == "let_declaration") {
        names(field(node, "pattern"), bindings, visibleAfterInitializer(node, bindingScope));
    } else if (type == "var_spec") {
        children(node, [&](TSNode child, std::string_view key) {
            if (key == "name") {
                names(child, bindings, visibleAfterInitializer(node, bindingScope));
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
    }
}

} // namespace treemcp::Graph
