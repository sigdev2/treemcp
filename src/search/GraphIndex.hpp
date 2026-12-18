#ifndef TREEMCP_GRAPHINDEX_HPP
#define TREEMCP_GRAPHINDEX_HPP

#include "SearchStop.hpp"

#include <QHash>
#include <QJsonObject>
#include <QSet>
#include <tree_sitter/api.h>

namespace treemcp::Graph {

struct Target {
    QString domain;
    QString name;
    bool inferExtension = false;
    bool conditional = false;
};

struct Bindings {
    qsizetype parent = -1;
    qsizetype namePrefix = 0;
    bool namespaceScope = false;
    bool exported = false;
    QSet<QString> shadowed;
    QHash<QString, Target> imports;
};

struct File {
    QString path;
    QString domain;
    QString scriptStem;
    qsizetype scope;
};

struct Function {
    qsizetype file;
    QString name;
    TSRange range;
    bool dynamic;
    bool internal;
    qsizetype declaredIn = -1;
    qsizetype bodyScope = -1;
};

struct Site {
    qsizetype caller;
    qsizetype scope;
    QString spelling;
    TSRange range;
    QString reason;
    QList<qsizetype> candidates {};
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
    const QString separator;
    QList<Bindings> scopes;
    QList<File> files;
    QList<Function> functions;
    QList<Site> sites;
    QSet<QString> fields;
    static constexpr qsizetype BUDGET = 8 * 1024 * 1024;
    qsizetype remaining = BUDGET;
    bool full = false;
    bool incomplete = false;
};

} // namespace treemcp::Graph
#endif // TREEMCP_GRAPHINDEX_HPP
