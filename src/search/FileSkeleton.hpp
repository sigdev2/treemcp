#ifndef TREEMCP_FILESKELETON_HPP
#define TREEMCP_FILESKELETON_HPP

#include <functional>
#include <QByteArrayView>
#include <QJsonObject>
#include <tree_sitter/api.h>

namespace treemcp {
struct SearchStop;

// Stream declarations before outline display limits. Text views expire on
// callback return. Nodes borrow the input tree. Returning false stops extraction.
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
    TSNode function; // Inner callable, without decorators or a variable binding.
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
