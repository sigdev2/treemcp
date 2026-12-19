#include "ModuleImports.hpp"

#include "GrammarRules.hpp"
#include "Matches.hpp"
#include "ModulePaths.hpp"
#include "Syntax.hpp"

namespace treemcp::ModuleImports {
namespace {
using namespace ModulePaths;
using namespace Syntax;

constexpr qsizetype AMBIGUOUS = -2;
constexpr qsizetype MAX_SPELLING = 4096;

bool has(TSNode node, std::string_view type)
{
    return !ts_node_is_null(token(node, type));
}

QString unquote(const QString& literal)
{
    return literal.size() >= 2 ? literal.mid(1, literal.size() - 2) : QString();
}

// A type modifier on one specifier does not make the entire clause type-only.
bool onlyTypes(TSNode node, const SearchStop& stop)
{
    if (has(node, "type")) {
        return true;
    }
    const auto clause = firstNamed(node, "import_clause");
    const auto list = ts_node_is_null(clause) ? firstNamed(node, "export_clause") : firstNamed(clause, "named_imports");
    if (ts_node_is_null(list) || !ts_node_is_null(firstNamed(clause, "identifier"))) {
        return false;
    }
    bool found = false;
    children(list, [&](TSNode item, std::string_view) {
        if (typeOf(item) == "import_specifier" || typeOf(item) == "export_specifier") {
            found = has(item, "type");
            return found && !stop.requested();
        }
        return !stop.requested();
    });
    return found;
}

class Collector {
public:
    Collector(Index& data, QByteArrayView bytes) :
            index(data),
            source(bytes),
            file(data.files.last()),
            language(file.language),
            script(scriptLanguage(language))
    {
    }

    QString run(TSNode root)
    {
        const bool complete = walk(root, index.stop, [&](TSNode node, int) {
            if (index.full || !ts_node_is_named(node) || ts_node_is_extra(node)) {
                return false;
            }
            inspect(node);
            return !index.full;
        });
        if (!complete) {
            return QStringLiteral("Import traversal depth limit reached");
        }
        return issue;
    }

private:
    Index& index;
    const QByteArrayView source;
    File& file;
    const QString& language;
    const bool script;
    QString issue;

    QString text(TSNode node)
    {
        if (ts_node_is_null(node)) {
            return {};
        }
        const auto size = ts_node_end_byte(node) - ts_node_start_byte(node);
        if (size > MAX_SPELLING) {
            issue = "Module spelling exceeds 4096 bytes";
            return {};
        }
        return QString::fromUtf8(source.sliced(ts_node_start_byte(node), size));
    }

    void
        add(TSNode node,
            const QString& kind,
            const QString& lookup,
            bool external = false,
            qsizetype parentImport = -1,
            bool typeOnly = false,
            bool sideEffect = false)
    {
        const auto spelling = text(node);
        if (spelling.isEmpty()) {
            return;
        }
        index.remaining -= 256 + 2 * (spelling.size() + lookup.size());
        if (index.remaining < 0) {
            index.full = true;
            return;
        }
        index.imports.append({ index.files.size() - 1,
                               sourceRange(node),
                               spelling,
                               kind,
                               lookup,
                               parentImport,
                               external,
                               typeOnly,
                               sideEffect });
    }

    void python(TSNode node)
    {
        const auto origin = field(node, "module_name");
        const auto name = text(origin);
        const auto base = pythonModule(file.path, name);
        const bool from = !ts_node_is_null(origin);
        const bool relativeOnly = from && name.startsWith('.') && name.count('.') == name.size();
        // Resolve a named origin once. If it has no provider, any of the
        // imported names could instead be a submodule of a namespace package.
        qsizetype parent = -1;
        if (from && (!relativeOnly || has(node, "wildcard_import"))) {
            if (name.isEmpty()) {
                return;
            }
            parent = index.imports.size();
            add(origin, "from", "python:" + base, !name.startsWith('.'));
            if (index.full) {
                return;
            }
        }
        const auto prefix = base.isEmpty() ? QString() : base + "/";
        children(node, [&](TSNode child, std::string_view key) {
            if (key == "name") {
                const auto part = typeOf(child) == "aliased_import" ? field(child, "name") : child;
                const auto path = pythonModule(file.path, text(part));
                add(part, from ? "from" : "import", "python:" + prefix + path, !from, parent);
            }
            return !index.full && !index.stop.requested();
        });
    }

    void scriptImport(TSNode node, bool reexport)
    {
        const auto literal = field(node, "source");
        if (ts_node_is_null(literal)) {
            return;
        }
        const auto path = unquote(text(literal));
        const bool external = !path.startsWith("./") && !path.startsWith("../");
        const auto local = relative(file.path, path);
        const auto key = explicitScriptExtension(local) ? "file:" + local : "script:" + local;
        const bool effect = !reexport && ts_node_is_null(firstNamed(node, "import_clause"));
        add(literal,
            reexport ? "reexport" : "import",
            external ? QString() : key,
            external,
            -1,
            onlyTypes(node, index.stop),
            effect);
    }

    void rust(TSNode node, bool declaration)
    {
        if (declaration && !ts_node_is_null(field(node, "body"))) {
            return;
        }
        auto part = field(node, declaration ? "name" : "argument");
        if (typeOf(part) == "use_as_clause") {
            part = field(part, "path");
        }
        auto path = text(part);
        if (path.isEmpty()) {
            return;
        }
        const bool local =
            declaration || path.startsWith("crate::") || path.startsWith("self::") || path.startsWith("super::");
        if (path.startsWith("crate::") || path.startsWith("self::")) {
            path = path.section("::", 1);
        } else if (path.startsWith("super::")) {
            path = "../" + path.section("::", 1);
        }
        path = path.section("::", 0, 0);
        QString key;
        if (local && !path.contains('{')) {
            key = "rust:" + relative(file.path, path);
        }
        add(part, declaration ? "mod" : "use", key, !local);
    }

    void inspect(TSNode node)
    {
        const auto type = typeOf(node);
        if (script && (type == "import_statement" || type == "export_statement")) {
            scriptImport(node, type == "export_statement");
        } else if (language == "python" && (type == "import_statement" || type == "import_from_statement")) {
            python(node);
        } else if (type == "preproc_include") {
            const auto part = field(node, "path");
            const auto spelling = text(part);
            const auto key = spelling.startsWith('"') ? "file:" + relative(file.path, unquote(spelling)) : QString();
            add(part, "include", key, spelling.startsWith('<'));
        } else if (language == "rust" && (type == "mod_item" || type == "use_declaration")) {
            rust(node, type == "mod_item");
        } else if (language == "go" && type == "import_spec") {
            const auto part = field(node, "path");
            add(part, "import", "go:" + unquote(text(part)), true, -1, false, text(field(node, "name")) == "_");
        } else if (language == "haskell" && type == "header") {
            index.provide("haskell:" + text(field(node, "module")));
        } else if (language == "haskell" && type == "import") {
            const auto part = field(node, "module");
            add(part, "import", "haskell:" + text(part), true);
        } else if (
            type == "package_declaration" || type == "package_header" || type == "namespace_definition" ||
            type == "namespace_declaration" || type == "file_scoped_namespace_declaration")
        {
            if (language == "kotlin" || language == "java" || language == "csharp" || language == "php") {
                file.domain = text(firstNamed(node)).replace('\\', '.');
                if (!file.domain.isEmpty()) {
                    index.provide(language + ":" + file.domain);
                }
            }
        } else if (
            (language == "java" && type == "import_declaration") || (language == "kotlin" && type == "import") ||
            (language == "csharp" && type == "using_directive") ||
            (language == "php" && type == "namespace_use_clause"))
        {
            auto part = firstNamed(node);
            if (language == "csharp" && !ts_node_is_null(field(node, "name"))) {
                part = ts_node_next_named_sibling(field(node, "name"));
            }
            auto name = text(part).replace('\\', '.');
            if (language == "php" && typeOf(ts_node_parent(node)) == "namespace_use_group") {
                name.prepend(text(firstNamed(ts_node_parent(ts_node_parent(node)), "namespace_name")) + ".");
            }
            const auto key = language + ":" + name;
            add(part, type == "using_directive" ? "using" : "import", key, true);
        } else if (language == "swift" || language == "ruby" || language == "zig") {
            const auto part = GrammarRules::importName(language, node, source);
            if (ts_node_is_null(part)) {
                return;
            }
            const auto path = unquote(text(part));
            const bool ruby = language == "ruby" && text(field(node, "method")) == "require_relative";
            const bool local = ruby || (language == "zig" && path.endsWith(".zig"));
            const auto suffix = ruby && !path.endsWith(".rb") ? ".rb" : "";
            add(part,
                language == "ruby" ? "require" : "import",
                local ? "file:" + relative(file.path, path + suffix) : QString(),
                !local);
        }
    }
};
} // namespace

QString Import::resolution() const
{
    if (destination >= 0) {
        return QStringLiteral("resolved");
    }
    if (destination == AMBIGUOUS) {
        return QStringLiteral("ambiguous");
    }
    return external ? QStringLiteral("external") : QStringLiteral("unresolved");
}

void Index::provide(const QString& key)
{
    const auto id = files.size() - 1;
    const auto found = targets.find(key);
    if (found != targets.end()) {
        if (*found != id) {
            *found = AMBIGUOUS;
        }
        return;
    }
    remaining -= 128 + 2 * key.size();
    if (remaining < 0) {
        full = true;
        return;
    }
    targets.insert(key, id);
}

QString Index::collect(TSNode root, QByteArrayView source, const QString& path, const QString& language)
{
    files.append({ path, language, {} });
    provide("file:" + path);
    if (scriptLanguage(language)) {
        provide("script:" + stem(path));
    } else if (language == "python") {
        provide("python:" + module(path));
    } else if (language == "rust") {
        const auto key = stem(path);
        provide("rust:" + (key.endsWith("/mod") ? key.chopped(4) : key));
    } else if (language == "go") {
        provide("go:" + directory(path).chopped(1));
    }
    return Collector(*this, source).run(root);
}

void Index::resolve()
{
    for (auto& item : imports) {
        if (stop.requested()) {
            return;
        }
        item.destination = targets.value(item.lookup, -1);
        if (item.parentImport >= 0) {
            auto& parent = imports[item.parentImport];
            if (parent.destination != -1 || item.destination == -1) {
                item.lookup.clear();
            } else {
                parent.lookup.clear();
            }
        }
    }
    imports.removeIf([](const Import& item) { return item.kind == "from" && item.lookup.isEmpty(); });
}

} // namespace treemcp::ModuleImports
