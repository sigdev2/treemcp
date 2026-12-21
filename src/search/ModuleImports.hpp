#ifndef TREEMCP_MODULEIMPORTS_HPP
#define TREEMCP_MODULEIMPORTS_HPP

#include "SearchStop.hpp"

#include <QHash>
#include <QString>
#include <tree_sitter/api.h>

namespace treemcp::ModuleImports {

struct File {
    QString path;
    QString language;
    QString domain;
    int declarations = 0;
};

struct Import {
    qsizetype source;
    TSRange range;
    QString spelling;
    QString kind;
    QString lookup;
    qsizetype parentImport = -1;
    bool external = false;
    bool typeOnly = false;
    bool sideEffect = false;
    qsizetype destination = -1;
    bool suppressed = false; // Redundant Python origin or submodule fallback.

    QString resolution() const;
};

// Only path keys and spelling ranges survive the current syntax tree.
struct Index {
    explicit Index(const SearchStop& observer) :
            stop(observer)
    {
    }
    QString collect(TSNode root, QByteArrayView source, const QString& path, const QString& language);
    void provide(const QString& key);
    void resolve();

    const SearchStop& stop;
    QList<File> files;
    QList<Import> imports;
    QHash<QString, qsizetype> targets;
    qsizetype remaining = 8 * 1024 * 1024;
    bool full = false;

private:
    void resolveRust();
};

} // namespace treemcp::ModuleImports
#endif // TREEMCP_MODULEIMPORTS_HPP
