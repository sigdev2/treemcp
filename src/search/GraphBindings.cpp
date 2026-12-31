#include "GraphCollector.hpp"

#include "FileSkeleton.hpp"
#include "GrammarRules.hpp"
#include "ModulePaths.hpp"
#include "Syntax.hpp"

#include <utility>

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

void Collector::bindPython(qsizetype scope, const QString& local, PythonBinding binding, const QString& module)
{
    auto& names = index.scopes[scope].pythonNames;
    const bool top = scope == file.scope;
    // The global symbol table already indexes module functions. Only record
    // an additional binding when a conditional definition conflicts with one.
    if (top && binding.kind == PythonKind::Function) {
        if (!binding.conditional) {
            names.remove(local);
            return;
        }
        if (!names.contains(local)) {
            return;
        }
    }
    if (local.isEmpty() || !index.charge(local.size() + binding.domain.size() + binding.name.size())) {
        return;
    }
    auto& history = names[local];
    const auto start = binding.start;
    const bool same = !history.isEmpty() && history.last().kind == binding.kind &&
        history.last().domain == binding.domain && history.last().name == binding.name;
    if (same) {
        history.last().conditional &= binding.conditional;
    } else {
        if (binding.conditional && (!history.isEmpty() || binding.kind == PythonKind::Class)) {
            binding = { PythonKind::Unknown, start };
        }
        // Functions read module globals at execution time. Only local names
        // need a history in source order.
        if (top) {
            history.clear();
        }
        history.append(std::move(binding));
    }
    auto& current = history.last();
    if (!module.isEmpty() && current.kind == PythonKind::Import && !current.modules.contains(module) &&
        index.charge(module.size()))
    {
        current.modules.insert(module, start);
    }
}

void Collector::pythonImport(TSNode node, qsizetype scope, bool conditional)
{
    const auto origin = field(node, "module_name");
    const bool from = !ts_node_is_null(origin);
    const auto path = pythonModule(file.path, pythonName(text(origin)));
    children(node, [&](TSNode child, std::string_view key) {
        if (key != "name") {
            return !index.stop.requested();
        }
        const bool aliased = typeOf(child) == "aliased_import";
        const auto name = pythonName(text(aliased ? field(child, "name") : child));
        const auto local = aliased ? text(field(child, "alias")) : name.section('.', 0, 0);
        PythonBinding target { PythonKind::Import, ts_node_end_byte(child), conditional };
        QString module;
        if (!from) {
            target.domain = aliased ? pythonPath(name) : local;
            if (!aliased && name != local) {
                module = name;
            }
        } else if (path) {
            if (path->isEmpty() && typeOf(origin) == "relative_import") {
                target.domain = name;
            } else {
                target.domain = *path;
                target.name = name;
            }
        }
        // An out-of-project import still binds its local spelling.
        bindPython(scope, local, std::move(target), module);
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
        (index.language == "go" && scope != file.scope &&
         (type == "short_var_declaration" || type == "var_spec" || type == "receive_statement")))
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
        bind(bindings, text(node), {}, index.native && !visibleFrom ? ts_node_start_byte(node) : visibleFrom);
    } else if (index.native && type.ends_with("parameter_declaration")) {
        names(nativeBinding(field(node, "declarator"), true), bindings, visibleFrom, depth + 1);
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
    }
}

void Collector::phpImports(TSNode node, qsizetype scope)
{
    const auto group = field(node, "body");
    const bool grouped = !ts_node_is_null(group);
    const auto prefix = grouped ? text(firstNamed(node, "namespace_name")) + "." : QString();
    // For a comma list the grammar attaches the common modifier to the first clause.
    const auto modifiers = grouped ? node : firstNamed(node, "namespace_use_clause");
    if (hasToken(modifiers, "const")) {
        return;
    }
    const bool functions = hasToken(modifiers, "function");
    auto& names = index.phpNamespaces[scope];
    children(grouped ? group : node, [&](TSNode clause, std::string_view) {
        if (typeOf(clause) == "namespace_use_clause" && !hasToken(clause, "const")) {
            const auto path = phpName(prefix + text(firstNamed(clause)));
            const auto alias = text(field(clause, "alias"));
            const auto local = alias.isEmpty() ? path.section('.', -1) : alias;
            if (!local.isEmpty() && !path.isEmpty() && index.charge(local.size() + path.size())) {
                auto& table = functions || hasToken(clause, "function") ? names.functions : names.types;
                table.insert(phpKey(local), phpKey(path));
            }
        }
        return !index.full && !index.stop.requested();
    });
}

void Collector::kotlinCompanion(TSNode node)
{
    // Only direct members are callable through the enclosing class.
    // An unnamed object also has the source-level name Companion.
    const auto name = field(node, "name");
    const bool unnamed = ts_node_is_null(name);
    const auto qualifier = unnamed ? QStringLiteral("companion.") : text(name) + ".";
    children(firstNamed(node, "class_body"), [&](TSNode child, std::string_view) {
        const auto entry = definitions.constFind(child.id);
        if (entry != definitions.cend()) {
            const auto& fn = index.functions.at(entry->id);
            const auto owner = QStringView(fn.name).first(fn.localOffset);
            if (!owner.endsWith(qualifier)) {
                return !index.stop.requested();
            }
            const auto prefix = owner.chopped(qualifier.size()).toString();
            const auto local = fn.localName().toString();
            if (!index.charge(prefix.size() + local.size())) {
                return false;
            }
            index.companionAliases.append({ entry->id, prefix + local });
            if (unnamed) {
                if (!index.charge(fn.name.size())) {
                    return false;
                }
                index.companionAliases.append({ entry->id, prefix + "Companion." + local });
            }
        }
        return !index.stop.requested();
    });
}

void Collector::importBinding(TSNode node, Bindings& bindings)
{
    const auto dottedName = [&](TSNode part) {
        const auto key = GrammarRules::qualifiedName(part, source, 1024, index.stop);
        return key.isEmpty() ? text(part) : key;
    };
    const auto type = typeOf(node);
    if (type == "package_header" && index.language == "kotlin") {
        file.domain = dottedName(firstNamed(node, "qualified_identifier"));
    } else if (type == "header" && index.language == "haskell") {
        file.domain = text(field(node, "module"));
    } else if (type == "import" && index.language == "haskell") {
        const auto moduleName = text(field(node, "module"));
        const auto alias = text(field(node, "alias"));
        Target target { moduleName, {} };
        const auto list = field(node, "names");
        if (!ts_node_is_null(list)) {
            target.onlyListed = !hasToken(node, "hiding");
            children(list, [&](TSNode item, std::string_view key) {
                if (key == "name") {
                    auto symbol = field(item, "variable");
                    if (ts_node_is_null(symbol)) {
                        symbol = firstNamed(field(item, "operator"));
                    }
                    const auto name = text(symbol);
                    if (!name.isEmpty() && index.charge(name.size())) {
                        target.listed.insert(name);
                    }
                }
                return !index.full && !index.stop.requested();
            });
        }
        bind(bindings, alias.isEmpty() ? moduleName : alias, target);
    } else if (type == "import" && index.language == "kotlin" && !hasToken(node, "*")) {
        const auto path = dottedName(firstNamed(node, "qualified_identifier"));
        const auto name = path.section('.', -1);
        const auto alias = text(firstNamed(node, "identifier"));
        bind(bindings, alias.isEmpty() ? name : alias, { ".", path });
    } else if (type == "using_directive") {
        const auto alias = field(node, "name");
        if (!ts_node_is_null(alias)) {
            const auto target = namedChild(node, 1);
            bind(bindings, text(alias), { file.domain, dottedName(target) });
        }
    } else if (type == "variable_declaration" && index.language == "zig") {
        const auto name = text(firstNamed(node, "identifier"));
        const auto imported = GrammarRules::importName(index.language, firstNamed(node, "builtin_function"), source);
        auto path = text(imported);
        if (path.startsWith('"') && path.endsWith(".zig\"")) {
            const auto target = relative(file.path, path.mid(1, path.size() - 2));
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
    } else if (
        (type == "parameter" && index.language != "kotlin") ||
        (index.language == "ruby" && (type == "optional_parameter" || type == "keyword_parameter")))
    {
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

void Collector::recordBindings(TSNode node, const WalkContext& context)
{
    const auto type = typeOf(node);
    const auto bindingScope = context.bindingScope();
    auto& bindings = index.scopes[bindingScope];
    if (type == "package_clause") {
        file.domain = directory(file.path) + text(firstNamed(node, "package_identifier"));
    } else if (type == "package_declaration" && index.language == "java") {
        file.domain = GrammarRules::javaName(node, source, 1024, index.stop).key;
        if (file.domain.isEmpty()) {
            walkIssue = QStringLiteral("Cannot identify Java package within graph limits");
        }
    } else if (index.language == "python" && (type == "import_from_statement" || type == "import_statement")) {
        pythonImport(node, bindingScope, context.conditional);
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
    } else if (context.owner < 0 && index.language == "cpp") {
        // File and namespace variables were collected with their qualified names.
        return;
    } else if (
        type == "assignment" || type == "augmented_assignment" || type == "short_var_declaration" ||
        type == "assignment_expression" || type == "for_statement" || type == "for_in_statement" ||
        type == "for_in_clause" || type == "range_clause" || type == "receive_statement")
    {
        names(field(node, "left"), bindings, visibleAfterInitializer(node, bindingScope));
    } else if (index.language == "python" && (type == "as_pattern" || type == "except_clause")) {
        names(field(node, "alias"), bindings);
    } else if (index.script && type == "catch_clause") {
        names(field(node, "parameter"), bindings);
    } else if (type == "type_switch_statement") {
        const auto value = field(node, "value");
        if (!ts_node_is_null(value)) {
            names(field(node, "alias"), bindings, ts_node_end_byte(value));
        }
    } else if (type == "let_declaration") {
        names(field(node, "pattern"), bindings, visibleAfterInitializer(node, bindingScope));
    } else if (type == "var_spec") {
        children(node, [&](TSNode child, std::string_view key) {
            if (key == "name") {
                names(child, bindings, visibleAfterInitializer(node, bindingScope));
            }
            return !index.full && !index.stop.requested();
        });
    } else if (index.language == "python" && type == "named_expression") {
        // A walrus in a comprehension binds in the containing function or module.
        names(field(node, "name"), index.scopes[varScope(context.scope, context.owner)]);
    } else if (type == "variable_declarator") {
        const auto value = index.script ? scriptValue(field(node, "value")) : TSNode {};
        if (!scriptFunctionValue(typeOf(value))) {
            names(field(node, "name"), bindings, index.language == "java" ? ts_node_start_byte(node) : 0);
        }
    } else if (
        index.language == "java" &&
        (type == "enhanced_for_statement" || type == "catch_formal_parameter" || type == "resource"))
    {
        const auto value = field(node, "value");
        names(field(node, "name"), bindings, ts_node_is_null(value) ? 0 : ts_node_end_byte(value));
    } else if (index.native && type == "catch_clause") {
        names(field(node, "parameters"), bindings);
    } else if (index.native && (type == "declaration" || type == "for_range_loop")) {
        children(node, [&](TSNode child, std::string_view key) {
            if (key == "declarator") {
                const auto right = field(node, "right");
                names(nativeBinding(child, false), bindings, ts_node_is_null(right) ? 0 : ts_node_end_byte(right));
            }
            return !index.full && !index.stop.requested();
        });
    }
}

} // namespace treemcp::Graph
