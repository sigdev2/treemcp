#include "ModuleImports.hpp"

#include "ModulePaths.hpp"

#include <QSet>

#include <utility>

namespace treemcp::ModuleImports {
namespace {

// Use declared ownership even when children are scanned first. A nearby
// lib.rs may belong to a different crate.
class RustModules {
public:
    explicit RustModules(const Index& data) :
            index(data),
            parents(data.files.size(), -1),
            roots(data.files.size(), -1)
    {
    }

    void collect()
    {
        QList<Sibling> siblings;
        for (const auto& item : index.imports) {
            if (index.stop.requested()) {
                return;
            }
            if (item.kind != "mod") {
                continue;
            }
            declarations.insert({ item.source, item.lookup });
            const auto& file = index.files.at(item.source);
            const auto child = find(file.domain, item.lookup);
            if (child >= 0) {
                link(item.source, child);
            } else if (child == -1) {
                const auto sibling = find(ModulePaths::directory(file.path), item.lookup);
                if (sibling != -1 && sibling != item.source) {
                    siblings.append({ item.source, sibling });
                }
            }
        }

        const auto standalone = linkSiblings(siblings);
        for (qsizetype id = 0; id < index.files.size() && !index.stop.requested(); ++id) {
            const auto& file = index.files.at(id);
            if (file.language == "rust" && parents.at(id) == -1) {
                const auto name = file.path.section('/', -1);
                if (name == "lib.rs" || name == "main.rs" || standalone.contains(id)) {
                    roots[id] = id;
                }
            }
        }
    }

    qsizetype resolve(const Import& item)
    {
        auto id = item.source;
        if (item.kind == "mod") {
            return find(domain(id), item.lookup);
        }
        auto path = QStringView(item.lookup);
        if (path.startsWith(u"crate::")) {
            id = crateRoot(id);
            path = path.sliced(7);
        } else if (path.startsWith(u"self::")) {
            path = path.sliced(6);
        } else {
            while (id >= 0 && path.startsWith(u"super::")) {
                id = parents.at(id);
                path = path.sliced(7);
            }
        }
        // Only a final item may belong to the preceding module. An absent
        // declared child is a missing file, even at the end of the path.
        bool entered = id >= 0 && id != item.source;
        while (id >= 0 && !index.stop.requested()) {
            const auto split = path.indexOf(u"::");
            const auto name = (split < 0 ? path : path.left(split)).toString();
            if (name.isEmpty() || name.contains('{') || name == "super") {
                return -1;
            }
            if (!declarations.contains({ id, name })) {
                return entered && split < 0 ? id : -1;
            }
            id = find(domain(id), name);
            if (split < 0) {
                return id;
            }
            entered = true;
            path = path.sliced(split + 2);
        }
        return id;
    }

private:
    const Index& index;
    QList<qsizetype> parents;
    QList<qsizetype> roots;
    QSet<std::pair<qsizetype, QString>> declarations;

    QString domain(qsizetype id) const
    {
        const auto& file = index.files.at(id);
        return roots.at(id) == id ? ModulePaths::directory(file.path) : file.domain;
    }

    qsizetype find(const QString& directory, const QString& name) const
    {
        return index.targets.value("rust:" + directory + name, -1);
    }

    void link(qsizetype owner, qsizetype child)
    {
        if (owner == child) {
            return;
        }
        auto& parent = parents[child];
        if (parent == -1) {
            parent = owner;
        } else if (parent >= 0 && index.files.at(parent).domain != index.files.at(owner).domain) {
            parent = -2;
        }
    }

    struct Sibling {
        qsizetype owner;
        qsizetype child;
    };

    // A standalone crate can declare siblings. Only infer a root when
    // nothing else claims that file as a child. Explicit parents win.
    QSet<qsizetype> linkSiblings(const QList<Sibling>& siblings)
    {
        QSet<qsizetype> children;
        for (const auto& [owner, child] : siblings) {
            if (parents.at(owner) == -1 && child >= 0) {
                children.insert(child);
            }
        }
        QSet<qsizetype> standalone;
        for (const auto& [owner, child] : siblings) {
            if (parents.at(owner) == -1 && !children.contains(owner)) {
                standalone.insert(owner);
                if (child >= 0 && parents.at(child) == -1) {
                    parents[child] = owner;
                }
            }
        }
        return standalone;
    }

    qsizetype crateRoot(qsizetype source)
    {
        auto id = source;
        for (auto remaining = parents.size(); remaining && roots.at(id) == -1 && parents.at(id) >= 0; --remaining) {
            if (index.stop.requested()) {
                return -1;
            }
            id = parents.at(id);
        }
        roots[source] = roots.at(id);
        return roots.at(id);
    }
};

} // namespace

void Index::resolveRust()
{
    RustModules modules(*this);
    modules.collect();
    for (auto& item : imports) {
        if (stop.requested()) {
            return;
        }
        if (files.at(item.source).language == "rust" && !item.external) {
            item.destination = modules.resolve(item);
        }
    }
}

} // namespace treemcp::ModuleImports
