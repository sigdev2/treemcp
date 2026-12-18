#include "GraphIndex.hpp"

#include "FileSkeleton.hpp"
#include "Matches.hpp"
#include "Syntax.hpp"

#include <QDir>

namespace treemcp::Graph {
namespace {

using namespace Syntax;
constexpr qsizetype MAX_FUNCTIONS = 16384;
constexpr qsizetype MAX_SITES = 65536;
constexpr int MAX_DEPTH = 96;

QString directory(const QString& path)
{
    return path.left(path.lastIndexOf('/') + 1);
}

QString module(QString path)
{
    if (path.lastIndexOf('.') > path.lastIndexOf('/')) {
        path.truncate(path.lastIndexOf('.'));
    }
    if (path.endsWith("/__init__")) {
        path.chop(9);
    }
    return path;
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

    void run(TSNode root)
    {
        const bool complete = visitFunctions(
            root,
            source,
            index.arguments,
            index.stop,
            [&](const QString& name, TSNode range, TSNode node, TSNode body, bool member) {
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
                    if (type == "static") {
                        fixed = true;
                    }
                    return !ts_node_eq(child, body) && !index.stop.requested();
                });
                dynamic |= (index.language == "java" || index.script) && member && !fixed;
                definitions.insert(node.id, { index.functions.size(), body });
                index.functions.append({ index.files.size() - 1,
                                         name,
                                         sourceRange(range),
                                         dynamic,
                                         internal || name.contains("(anonymous)") });
                return true;
            });
        index.incomplete |= !complete;
        if (!index.full) {
            walk(root, -1, 0);
        }
    }

private:
    struct Definition {
        qsizetype id;
        TSNode body;
    };
    Index& index;
    const QByteArray& source;
    File& file;
    QHash<const void*, Definition> definitions;

    QString text(TSNode node)
    {
        if (ts_node_is_null(node)) {
            return {};
        }
        const auto start = ts_node_start_byte(node);
        const auto length = ts_node_end_byte(node) - start;
        if (length > 1024) {
            index.incomplete = true;
            return {};
        }
        return QString::fromUtf8(source.constData() + start, length);
    }

    void bind(Bindings& scope, const QString& name, const Target& target = Target {})
    {
        if (name.isEmpty() || !index.charge(name.size() + target.domain.size() + target.name.size())) {
            return;
        }
        if (target.domain.isEmpty() || scope.imports.contains(name)) {
            scope.shadowed.insert(name);
        } else {
            scope.imports.insert(name, target);
        }
    }

    void pythonImport(TSNode node, Bindings& bindings)
    {
        const bool from = typeOf(node) == "import_from_statement";
        auto path = text(field(node, "module_name"));
        if (path.startsWith('.')) {
            auto base = directory(file.path);
            path.remove(0, 1);
            while (path.startsWith('.')) {
                base.chop(1);
                base = directory(base);
                path.remove(0, 1);
            }
            path = base + path.replace('.', '/');
            if (path.endsWith('/')) {
                path.chop(1);
            }
        } else {
            path.replace('.', '/');
        }
        children(node, [&](TSNode child, std::string_view key) {
            if (key == "name") {
                const bool aliased = typeOf(child) == "aliased_import";
                const auto name = text(aliased ? field(child, "name") : child);
                const auto local = aliased ? text(field(child, "alias")) : name;
                if (from && path.isEmpty() && typeOf(field(node, "module_name")) == "relative_import") {
                    bind(bindings, local, { name, {} });
                } else if (from) {
                    bind(bindings, local, { path, name });
                } else {
                    bind(bindings, local, { QString(name).replace('.', '/'), {} });
                }
            }
            return !index.full && !index.stop.requested();
        });
    }

    void scriptImport(TSNode node, Bindings& bindings)
    {
        const auto literal = text(field(node, "source"));
        const auto path = literal.mid(1, literal.size() - 2);
        if (!path.startsWith("./") && !path.startsWith("../")) {
            return;
        }
        const auto domain = module(QDir::cleanPath(directory(file.path) + path));
        const auto clause = ts_node_named_child(node, 0);
        if (typeOf(clause) != "import_clause") {
            return;
        }
        children(clause, [&](TSNode group, std::string_view) {
            if (typeOf(group) == "named_imports") {
                children(group, [&](TSNode item, std::string_view) {
                    if (typeOf(item) == "import_specifier") {
                        const auto name = text(field(item, "name"));
                        const auto alias = field(item, "alias");
                        bind(bindings, ts_node_is_null(alias) ? name : text(alias), { domain, name });
                    }
                    return !index.full && !index.stop.requested();
                });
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
            index.incomplete = true;
            return;
        }
        const auto type = typeOf(node);
        if (type == "identifier") {
            bind(bindings, text(node));
        } else if (
            type != "attribute" && type != "subscript" && type != "field_expression" && type != "member_expression" &&
            type != "type" && type != "function_declarator")
        {
            children(node, [&](TSNode child, std::string_view key) {
                if (ts_node_is_named(child) && key != "type" && key != "value" && key != "default_value") {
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
    bool simpleCallee(TSNode node, int depth)
    {
        const auto type = typeOf(node);
        if (type == "identifier" || type == "property_identifier" || type == "field_identifier" ||
            type == "namespace_identifier" || type == "type_identifier" || type == "this" || type == "self" ||
            type == "crate" || type == "super")
        {
            return true;
        }
        if (depth >= MAX_DEPTH ||
            (type != "attribute" && type != "member_expression" && type != "field_expression" &&
             type != "selector_expression" && type != "qualified_identifier" && type != "scoped_identifier" &&
             type != "pointer_expression" && type != "parenthesized_expression"))
        {
            return false;
        }
        bool simple = true;
        children(node, [&](TSNode child, std::string_view) {
            simple = !index.stop.requested() && (!ts_node_is_named(child) || simpleCallee(child, depth + 1));
            return simple;
        });
        return simple;
    }

    QString spellingOf(TSNode node)
    {
        return simpleCallee(node, 0) ? text(node) : QStringLiteral("(expression)");
    }

    void call(TSNode node, qsizetype owner)
    {
        const bool java = typeOf(node) == "method_invocation";
        const auto function = field(node, java ? "name" : "function");
        if (ts_node_is_null(function)) {
            index.incomplete = true;
            return;
        }
        const auto type = typeOf(function);
        auto spelling = spellingOf(function);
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
        if (spelling.contains("(expression)") && reason.isEmpty()) {
            reason = "indirect";
        }
        if (spelling.isEmpty()) {
            index.incomplete = true;
            return;
        }
        if (index.sites.size() == MAX_SITES || !index.charge(spelling.size())) {
            index.full = true;
            return;
        }
        index.sites.append({ owner, spelling, sourceRange(node), reason });
    }

    void walk(TSNode node, qsizetype owner, int depth, bool exported = false)
    {
        if (depth >= MAX_DEPTH) {
            index.incomplete = true;
            return;
        }
        const auto type = typeOf(node);
        if (type == "function_definition" || type == "function_declaration" || type == "function_item" ||
            type == "generator_function_declaration" || type == "method_declaration" || type == "method_definition" ||
            type == "constructor_declaration" || type == "arrow_function" || type == "function_expression")
        {
            const auto it = definitions.constFind(node.id);
            if (it != definitions.cend()) {
                auto& function = index.functions[it->id];
                function.parent = owner;
                function.internal |= index.script && !exported;
                auto parameters = field(node, "parameters");
                if (index.native) {
                    auto decl = field(node, "declarator");
                    for (int i = 0; i < MAX_DEPTH && !ts_node_is_null(decl); ++i) {
                        if (typeOf(decl) == "function_declarator") {
                            parameters = field(decl, "parameters");
                            break;
                        }
                        decl = field(decl, "declarator");
                    }
                }
                names(parameters, function.bindings);
                names(field(node, "parameter"), function.bindings);
                walk(it->body, it->id, depth + 1);
            }
            return;
        }
        if (type == "lambda" || type == "lambda_expression" || type == "func_literal") {
            return;
        }
        if (type == "class_definition" || type == "class_declaration" || type == "class_specifier" ||
            type == "struct_specifier")
        {
            const auto body = field(node, "body");
            if (!ts_node_is_null(body)) {
                children(body, [&](TSNode item, std::string_view) {
                    const auto childType = typeOf(item);
                    if (childType == "decorated_definition" || childType == "template_declaration" ||
                        childType == "class_definition" || childType == "class_declaration" ||
                        childType == "class_specifier" || childType == "struct_specifier" ||
                        definitions.contains(item.id))
                    {
                        walk(item, -1, depth + 1, exported);
                    }
                    return !index.full && !index.stop.requested();
                });
            }
            return;
        }
        auto& bindings = owner < 0 ? file.bindings : index.functions[owner].bindings;
        if (type == "package_clause" || type == "package_declaration") {
            file.domain =
                (type == "package_clause" ? directory(file.path) : QString()) + text(ts_node_named_child(node, 0));
        } else if (index.language == "python" && (type == "import_from_statement" || type == "import_statement")) {
            pythonImport(node, bindings);
        } else if (index.script && type == "import_statement") {
            scriptImport(node, bindings);
        } else if (
            type == "assignment" || type == "augmented_assignment" || type == "short_var_declaration" ||
            type == "assignment_expression" || type == "for_statement")
        {
            names(field(node, "left"), bindings);
        } else if (type == "let_declaration") {
            names(field(node, "pattern"), bindings);
        } else if (type == "variable_declarator" || type == "var_spec" || type == "named_expression") {
            const auto value = typeOf(field(node, "value"));
            if (value != "arrow_function" && value != "function_expression") {
                names(field(node, "name"), bindings);
            }
        } else if (type == "declaration" && index.native) {
            children(node, [&](TSNode child, std::string_view key) {
                if (key == "declarator") {
                    names(child, bindings);
                }
                return !index.full && !index.stop.requested();
            });
        } else if (owner >= 0 && (type == "call" || type == "call_expression" || type == "method_invocation")) {
            call(node, owner);
        }
        children(node, [&](TSNode child, std::string_view) {
            if (!index.full && !index.stop.requested() && ts_node_is_named(child) && !ts_node_is_extra(child)) {
                walk(child, owner, depth + 1, exported || type == "export_statement");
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
        script(language == "javascript" || language == "typescript" || language == "tsx"),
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

void Index::collect(const QString& path, const QByteArray& source, TSNode root)
{
    if (!charge(2 * path.size())) {
        return;
    }
    files.append({ path, native || language == "java" ? QString() : module(path) });
    Collector(*this, source).run(root);
}

void Index::resolve()
{
    // A domain is a module, Java package, Go directory/package or native
    // linkage scope. A bare Python or script name never searches other files.
    using Key = std::pair<QString, QString>;
    using Candidates = QList<qsizetype>;
    QHash<Key, Candidates> symbols;
    QHash<Key, Candidates> local;
    QHash<std::pair<qsizetype, QString>, Candidates> nested;
    for (qsizetype i = 0; i < functions.size() && !stop.requested(); ++i) {
        const auto& fn = functions.at(i);
        const auto& file = files.at(fn.file);
        if (fn.parent >= 0) {
            nested[{ fn.parent, fn.name.section(separator, -1) }].append(i);
        } else if (fn.internal) {
            local[{ file.path, fn.name }].append(i);
        } else {
            symbols[{ file.domain, fn.name }].append(i);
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
        const auto& spelling = site.spelling;
        const auto head = spelling.section(separator, 0, 0);
        const bool dotted = spelling.contains('.');
        const auto lookup = [&](const QString& domain, const QString& name) {
            if (native || (script && domain == file.domain)) {
                site.candidates = local.value({ file.path, name });
            }
            if (site.candidates.isEmpty()) {
                site.candidates = symbols.value({ domain, name });
            }
        };
        for (auto id = site.caller;; id = functions.at(id).parent) {
            const auto& bindings = id < 0 ? file.bindings : functions.at(id).bindings;
            if (bindings.shadowed.contains(head)) {
                site.reason = dotted ? "dynamic" : "shadowed";
                break;
            }
            if (id >= 0) {
                site.candidates = nested.value({ id, spelling });
                if (!site.candidates.isEmpty()) {
                    break;
                }
                if (bindings.imports.isEmpty()) {
                    continue;
                }
            }
            auto imported = bindings.imports.constFind(head);
            auto prefixLength = head.size();
            if (dotted && language == "python" && !bindings.imports.isEmpty() && imported == bindings.imports.cend()) {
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
                auto name = imported->name + spelling.mid(prefixLength);
                if (name.startsWith('.')) {
                    name.remove(0, 1);
                }
                lookup(imported->domain, name);
                // "from pkg import sub" can name a submodule rather than a class.
                if (language == "python" && site.candidates.isEmpty() && !imported->name.isEmpty() && dotted) {
                    const auto submodule = imported->domain + "/" + imported->name;
                    lookup(submodule, spelling.mid(prefixLength + 1));
                }
            } else if (id >= 0) {
                continue;
            } else if (spelling.startsWith("::")) {
                lookup(file.domain, spelling.mid(2));
            } else if (language == "rust" && spelling.startsWith("crate::")) {
                lookup(file.domain, spelling.mid(7));
            } else {
                if (native || language == "java" || language == "rust") {
                    auto prefix = caller.name;
                    for (int depth = 0; depth < MAX_DEPTH && prefix.contains(separator); ++depth) {
                        prefix.truncate(prefix.lastIndexOf(separator));
                        lookup(file.domain, prefix + separator + spelling);
                        if (!site.candidates.isEmpty()) {
                            break;
                        }
                    }
                }
                if (site.candidates.isEmpty()) {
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
            if (functions.at(site.candidates.first()).dynamic) {
                site.candidates.clear();
                site.reason = "dynamic";
            }
        } else if (site.reason.isEmpty()) {
            site.reason = dotted ? "dynamic" : "notFound";
        }
    }
}

} // namespace treemcp::Graph
