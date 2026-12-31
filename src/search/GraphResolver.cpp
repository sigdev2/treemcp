#include "GraphIndex.hpp"

#include "ModulePaths.hpp"

#include <algorithm>
#include <iterator>
#include <utility>

namespace treemcp::Graph {
namespace {

// A domain is a module, Java package, Go directory/package or native
// linkage scope. A bare Python or script name never searches other files.
struct Symbols {
    using Key = std::pair<QString, QString>;
    using Candidates = QList<qsizetype>;
    QHash<Key, Candidates> global;
    QHash<Key, Candidates> classMethods;
    QHash<Key, Candidates> local;
    QHash<Key, Candidates> byStem;
    QHash<QString, Candidates> kotlinPaths;
    QHash<QString, const File*> scriptPaths, scriptStems;
    QHash<std::pair<qsizetype, QString>, Candidates> nested;

    explicit Symbols(const Index& index)
    {
        for (const auto& [id, alias] : index.companionAliases) {
            if (index.stop.requested()) {
                return;
            }
            const auto& fn = index.functions.at(id);
            const auto& domain = index.files.at(fn.file).domain;
            if (fn.declaredIn < 0) {
                global[{ domain, alias }].append(id);
                kotlinPaths[domain == "." ? alias : domain + "." + alias].append(id);
            }
        }
        for (const auto& [id, name] : index.namespaceAliases) {
            if (index.stop.requested()) {
                return;
            }
            const auto& fn = index.functions.at(id);
            local[{ index.files.at(fn.file).path, name }].append(id);
        }
        if (index.script) {
            for (const auto& file : index.files) {
                scriptPaths.insert(file.path, &file);
                scriptStems.insert(file.scriptStem, scriptStems.contains(file.scriptStem) ? nullptr : &file);
            }
        }
        for (qsizetype i = 0; i < index.functions.size() && !index.stop.requested(); ++i) {
            const auto& fn = index.functions.at(i);
            if (fn.synthetic) {
                continue;
            }
            const auto& file = index.files.at(fn.file);
            if (!fn.selfName.isEmpty()) {
                nested[{ fn.bodyScope, fn.selfName }].append(i);
            }
            if (fn.declaredIn >= 0) {
                // Strip the enclosing lexical scope. A local class still owns its methods.
                nested[{ fn.declaredIn, fn.name.mid(index.scopes.at(fn.declaredIn).namePrefix) }].append(i);
            } else if (index.language == "php") {
                auto& table = fn.singleton || fn.instanceOnly ? classMethods : global;
                table[{ file.domain, ModulePaths::phpKey(fn.name) }].append(i);
            } else if (fn.singleton) {
                classMethods[{ file.domain, fn.name }].append(i);
            } else if (fn.internal) {
                local[{ file.path, fn.name }].append(i);
            } else {
                global[{ file.domain, fn.name }].append(i);
                if (!index.namespaceAliases.isEmpty()) {
                    // Same-file declarations can compete with an implicit using directive.
                    auto visible = local.find({ file.path, fn.name });
                    if (visible != local.end()) {
                        visible->append(i);
                    }
                }
                if (index.script) {
                    byStem[{ file.scriptStem, fn.name }].append(i);
                } else if (index.language == "kotlin") {
                    // An imported path can contain both a package and an object.
                    // Keep all matching declarations in a shared candidate list.
                    const auto path = file.domain == "." ? fn.name : file.domain + "." + fn.name;
                    kotlinPaths[path].append(i);
                }
            }
        }
    }
};

// Each lookup proceeds from the innermost lexical scope to the file.
// A binding can stop the search even when it has no resolvable target.
class Resolution {
public:
    Resolution(const Index& data, const Symbols& table, Site& call) :
            index(data),
            symbols(table),
            site(call),
            caller(data.functions.at(call.caller)),
            file(data.files.at(caller.file)),
            language(data.language),
            spelling(call.lookupName(language)),
            head(spelling.section(index.separator, 0, 0)),
            dotted(spelling.contains('.')),
            classCall(
                language == "php" ? call.spelling.contains("::") : dotted || (language == "ruby" && caller.singleton))
    {
    }

    void run()
    {
        if (language == "php") {
            resolvePhp();
        } else {
            for (auto id = site.scope; id >= 0; id = index.scopes.at(id).parent) {
                if (resolveScope(id)) {
                    break;
                }
            }
        }
        classify();
    }

private:
    const Index& index;
    const Symbols& symbols;
    Site& site;
    const Function& caller;
    const File& file;
    const QString& language;
    const QString spelling;
    const QString head;
    const bool dotted;
    const bool classCall;

    void lookup(const QString& domain, const QString& name)
    {
        if (language == "cpp" && index.scopes.at(file.scope).shadowed.value(name, UINT32_MAX) <= site.range.start_byte)
        {
            site.reason = "shadowed";
            return;
        }
        if ((language == "ruby" || language == "php") && classCall) {
            site.candidates = symbols.classMethods.value({ domain, name });
            return;
        }
        if (index.native || (index.script && domain == file.domain)) {
            site.candidates = symbols.local.value({ file.path, name });
        }
        if (site.candidates.isEmpty()) {
            site.candidates = symbols.global.value({ domain, name });
        }
    }

    PhpNamespace phpNamespace() const
    {
        for (auto id = site.scope; id >= 0; id = index.scopes.at(id).parent) {
            if (index.phpNamespaces.contains(id)) {
                return index.phpNamespaces.value(id);
            }
        }
        return {};
    }

    void resolvePhp()
    {
        if (site.spelling.startsWith('\\')) {
            lookup(file.domain, spelling);
            return;
        }
        const auto& names = phpNamespace();
        if (site.spelling.startsWith("namespace\\", Qt::CaseInsensitive)) {
            lookup(file.domain, names.prefix + spelling.mid(head.size() + 1));
            return;
        }
        const auto& aliases = dotted ? names.types : names.functions;
        const auto alias = aliases.constFind(head);
        if (alias != aliases.cend()) {
            lookup(file.domain, *alias + spelling.mid(head.size()));
            return;
        }
        lookup(file.domain, names.prefix + spelling);
        // Only an unqualified function may fall back to the global namespace.
        if (!dotted && !names.prefix.isEmpty() && site.candidates.isEmpty()) {
            lookup(file.domain, spelling);
        }
    }

    bool resolvePython(const Bindings& bindings, qsizetype id)
    {
        const bool top = id == file.scope;
        const auto history = bindings.pythonNames.constFind(head);
        if (history == bindings.pythonNames.cend()) {
            if (top) {
                lookup(file.domain, spelling);
            }
            return top;
        }
        // A closure can run before or after its enclosing function rebinds a name.
        const bool local = id == caller.bodyScope;
        const auto position = local ? site.range.start_byte : UINT32_MAX;
        const auto after = std::upper_bound(
            history->cbegin(),
            history->cend(),
            position,
            [](uint32_t byte, const PythonBinding& binding) { return byte < binding.start; });
        if (after == history->cbegin() || (!local && !top && history->size() > 1)) {
            site.reason = dotted ? "dynamic" : "shadowed";
            return true;
        }
        const auto& binding = *std::prev(after);
        if (binding.kind == PythonKind::Unknown || (binding.kind == PythonKind::Class && !dotted) ||
            (binding.kind == PythonKind::Import && binding.domain.isEmpty()) ||
            (top && binding.conditional && symbols.global.contains({ file.domain, head })))
        {
            site.reason = dotted ? "dynamic" : "shadowed";
        } else if (binding.kind == PythonKind::Import) {
            resolvePythonImport(binding, position);
        } else if (top) {
            lookup(file.domain, spelling);
        } else {
            site.candidates = symbols.nested.value({ id, spelling });
        }
        return true;
    }

    void resolvePythonImport(const PythonBinding& imported, uint32_t position)
    {
        // Search dotted paths only within the current binding of the root name.
        const auto& modules = imported.modules;
        if (!modules.isEmpty()) {
            const auto visible = [&](const QString& name) {
                const auto it = modules.constFind(name);
                return it != modules.cend() && *it <= position;
            };
            if (visible(spelling)) {
                site.reason = "dynamic";
                return;
            }
            for (auto split = spelling.lastIndexOf('.'); split > head.size();
                 split = spelling.lastIndexOf('.', split - 1))
            {
                const auto module = spelling.left(split);
                if (visible(module)) {
                    lookup(ModulePaths::pythonPath(module), spelling.mid(split + 1));
                    return;
                }
            }
        }
        const auto suffix = spelling.mid(head.size());
        lookup(imported.domain, imported.name.isEmpty() ? suffix.mid(1) : imported.name + suffix);
        // "from pkg import sub" may name a submodule instead of a class.
        if (dotted && site.candidates.isEmpty() && !imported.name.isEmpty()) {
            lookup(imported.domain + "/" + imported.name, suffix.mid(1));
        }
    }

    bool resolveScope(qsizetype id)
    {
        const auto& bindings = index.scopes.at(id);
        // C++ file variables participate in qualified lookup after inner namespaces.
        if ((language != "java" || dotted) && !(language == "cpp" && id == file.scope) &&
            bindings.shadowed.value(head, UINT32_MAX) <= site.range.start_byte)
        {
            site.reason = dotted ? "dynamic" : "shadowed";
            return true;
        }
        if (language == "python") {
            return resolvePython(bindings, id);
        }
        if (id != file.scope) {
            if (!bindings.imports.contains(head)) {
                if (language == "java" && caller.declaredIn == id && caller.localOffset > bindings.namePrefix) {
                    const auto owner = caller.name.mid(bindings.namePrefix, caller.localOffset - bindings.namePrefix);
                    site.candidates = symbols.nested.value({ id, owner + spelling });
                }
                if (site.candidates.isEmpty()) {
                    site.candidates = symbols.nested.value({ id, spelling });
                }
                if (site.candidates.isEmpty() && bindings.localClasses.contains(head)) {
                    site.reason = "dynamic";
                    return true;
                }
                if (bindings.namespaceScope && site.candidates.isEmpty()) {
                    lookup(file.domain, caller.name.left(bindings.namePrefix) + spelling);
                }
            }
            if (!site.candidates.isEmpty()) {
                return true;
            }
        }
        if (!bindings.imports.isEmpty() && resolveImport(bindings)) {
            return true;
        }
        if (id != file.scope) {
            return false;
        }
        resolveFile();
        return true;
    }

    bool resolveImport(const Bindings& bindings)
    {
        auto imported = bindings.imports.constFind(head);
        auto prefixLength = head.size();
        if (dotted && language == "haskell") {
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

        if (imported == bindings.imports.cend()) {
            return false;
        }
        auto name = imported->name + spelling.mid(prefixLength);
        if (name.startsWith('.')) {
            name.remove(0, 1);
        }
        if (language == "haskell" && imported->onlyListed != imported->listed.contains(name)) {
            site.reason = "notFound";
        } else if (language == "kotlin") {
            site.candidates = symbols.kotlinPaths.value(name);
        } else if (index.script) {
            resolveScript(*imported, name, prefixLength);
        } else {
            lookup(imported->domain, name);
        }
        return true;
    }

    void resolveScript(const Target& imported, QString name, qsizetype prefixLength)
    {
        const auto* moduleFile = imported.inferExtension ? symbols.scriptStems.value(imported.domain)
                                                         : symbols.scriptPaths.value(imported.domain);
        if (moduleFile) {
            const auto alias = moduleFile->exports.constFind(imported.name);
            if (alias != moduleFile->exports.cend()) {
                name = *alias + spelling.mid(prefixLength);
                site.candidates = symbols.local.value({ moduleFile->path, name });
            }
            if (site.candidates.isEmpty()) {
                site.candidates = symbols.global.value({ moduleFile->path, name });
            }
        } else if (imported.inferExtension && symbols.scriptStems.contains(imported.domain)) {
            // A single exported symbol cannot disambiguate multiple modules.
            site.candidates = symbols.byStem.value({ imported.domain, name });
            if (site.candidates.size() < 2) {
                site.candidates.clear();
                site.reason = "dynamic";
            }
        }
    }

    void resolveFile()
    {
        if (language == "ruby" && site.spelling.startsWith("::")) {
            lookup(file.domain, spelling);
            return;
        }
        if (spelling.startsWith("::")) {
            lookup(file.domain, spelling.mid(2));
            return;
        }
        if (language == "rust" && spelling.startsWith("crate::")) {
            lookup(file.domain, spelling.mid(7));
            return;
        }
        if (language == "rust" && (spelling.startsWith("self::") || spelling.startsWith("super::"))) {
            // Only module components count, even inside an impl or nested function.
            auto module = caller.name.left(caller.rustModuleLength);
            QStringView rest(spelling);
            if (rest.startsWith(u"self::")) {
                rest = rest.sliced(6);
            } else {
                while (rest.startsWith(u"super::")) {
                    if (module.isEmpty()) {
                        return;
                    }
                    module.chop(2);
                    const auto split = module.lastIndexOf("::");
                    module.truncate(split < 0 ? 0 : split + 2);
                    rest = rest.sliced(7);
                }
            }
            lookup(file.domain, module + rest.toString());
            return;
        }
        if (index.native || language == "java" || language == "rust" || index.useHeaders) {
            resolveEnclosing();
        }
        if (site.candidates.isEmpty() && site.reason.isEmpty()) {
            lookup(file.domain, spelling);
        }
        if (language == "rust" && site.candidates.isEmpty() && spelling.contains("::")) {
            lookup(ModulePaths::directory(file.path) + head, spelling.section("::", 1));
        }
    }

    void resolveEnclosing()
    {
        // Skip the entire local name, including separators inside C++ conversion operators.
        const auto& separator = index.separator;
        auto prefix = caller.name.left(caller.localOffset);
        for (int depth = 0; depth < MAX_DEPTH && prefix.contains(separator); ++depth) {
            prefix.truncate(prefix.lastIndexOf(separator));
            const auto qualified = prefix + separator + spelling;
            if (index.native && index.fields.contains(qualified)) {
                site.reason = "shadowed";
                break;
            }
            lookup(file.domain, qualified);
            if (!site.candidates.isEmpty() || !site.reason.isEmpty()) {
                break;
            }
        }
    }

    void classify()
    {
        if (site.candidates.size() > 1) {
            site.reason = "multipleDefinitions";
        } else if (site.candidates.size() == 1) {
            const auto& target = index.functions.at(site.candidates.constFirst());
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
};

} // namespace

void Index::resolve()
{
    const Symbols symbols(*this);
    for (auto& site : sites) {
        if (stop.requested()) {
            return;
        }
        if (site.reason.isEmpty()) {
            Resolution(*this, symbols, site).run();
        }
    }
}

} // namespace treemcp::Graph
