#ifndef TREEMCP_FILESKELETON_HPP
#define TREEMCP_FILESKELETON_HPP

#include <functional>
#include <QByteArrayView>
#include <QJsonObject>
#include <tree_sitter/api.h>

namespace treemcp {
struct SearchStop;

// Node handles are borrowed for this parse only. Returning false stops extraction.
using FunctionVisitor =
    std::function<bool(const QString& qualified, TSNode range, TSNode function, TSNode body, bool member)>;
// Returns the first extraction issue, or an empty string on success.
QString visitFunctions(
    TSNode root,
    QByteArrayView source,
    const QJsonObject& arguments,
    const SearchStop& stop,
    const FunctionVisitor& visit);

// Stream declarations before outline display limits. All views and nodes
// expire on return from the callback.
struct Declaration {
    QString kind;
    QString name;
    QString qualified;
    TSNode identifier;
    TSNode range;
    QByteArrayView signature;
    bool clipped;
    bool member;
    TSNode body;
};
using DeclarationVisitor = std::function<bool(const Declaration&)>;
// Returns the first extraction issue, or an empty string on success.
QString visitDeclarations(
    TSNode root,
    QByteArrayView source,
    const QJsonObject& arguments,
    const SearchStop& stop,
    const DeclarationVisitor& visit);

QJsonObject fileSkeleton(TSNode root, QByteArrayView source, const QJsonObject& arguments, const SearchStop& stop);
} // namespace treemcp

#endif // TREEMCP_FILESKELETON_HPP
