#ifndef TREEMCP_GRAPHINDEX_HPP
#define TREEMCP_GRAPHINDEX_HPP

#include "SearchStop.hpp"

#include <QHash>
#include <QJsonObject>
#include <QSet>
#include <tree_sitter/api.h>

namespace treemcp::Graph {

inline constexpr int MAX_DEPTH = 96;

struct Target {
    QString domain; // An empty domain binds the name without a known destination.
    QString name;
    bool inferExtension = false;
    bool conditional = false;
    // Unaliased Python imports share a root binding. Replacing it drops all its module paths.
    QHash<QString, QString> pythonModules {};
};

struct Bindings {
    qsizetype parent = -1;
    qsizetype namePrefix = 0;
    bool namespaceScope = false;
    bool exported = false;
    QHash<QString, uint32_t> shadowed; // First byte where each binding hides an outer name.
    QSet<QString> pythonClasses;
    QHash<QString, Target> imports;
};

struct PhpNamespace {
    QString prefix;
    QHash<QString, QString> types;
    QHash<QString, QString> functions;
};

struct File {
    QString path;
    QString domain;
    QString scriptStem;
    qsizetype scope;
    QHash<QString, QString> exports {}; // Public name to local binding in a script export list.
};

struct Function {
    qsizetype file;
    QString name;
    qsizetype localOffset;
    TSRange range;
    bool dynamic;
    bool internal;
    qsizetype declaredIn = -1;
    qsizetype bodyScope = -1;
    QString selfName {};
    bool instanceOnly = false;
    bool singleton = false;
    QString testKind {};
    bool synthetic = false;
    QString originalLocal {};

    // A conversion operator can contain scope separators in its local spelling.
    QStringView localName() const
    {
        return originalLocal.isEmpty() ? QStringView(name).sliced(localOffset) : QStringView(originalLocal);
    }
};

struct Site {
    qsizetype caller;
    qsizetype scope;
    QString spelling;
    TSRange range;
    QString reason;
    int parentheses = 0;
    QList<qsizetype> candidates {};

    // Both resolution and incoming leads use this key. Keep spelling for the reply.
    QString lookupName(const QString& language) const;
};

struct Index {
    explicit Index(const QJsonObject& options, const SearchStop& observer);
    QString collect(const QString& path, const QByteArray& source, TSNode root);
    void resolve();
    bool charge(qsizetype characters);

    const QJsonObject& arguments;
    const SearchStop& stop;
    const QString language;
    const bool native;
    const bool script;
    const bool useHeaders;
    const bool includeTests;
    const QString separator;
    QList<Bindings> scopes;
    QHash<qsizetype, PhpNamespace> phpNamespaces;
    QList<File> files;
    QList<Function> functions;
    QList<Site> sites;
    QSet<QString> fields;
    static constexpr qsizetype BUDGET = 8 * 1024 * 1024;
    qsizetype remaining = BUDGET;
    bool full = false;
};

} // namespace treemcp::Graph
#endif // TREEMCP_GRAPHINDEX_HPP
