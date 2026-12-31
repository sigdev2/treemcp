#ifndef TREEMCP_FILESKELETON_HPP
#define TREEMCP_FILESKELETON_HPP

#include <functional>
#include <QByteArrayView>
#include <QJsonObject>
#include <span>
#include <tree_sitter/api.h>

namespace treemcp {
struct SearchStop;

// Stream declarations before outline display limits. Text views expire on
// callback return. Nodes borrow the input tree. Returning false stops extraction.
struct Declaration {
    QString kind;
    QString name;
    QString qualified;
    TSRange identifier;
    TSRange range;
    QByteArrayView signature;
    bool clipped;
    bool member;
    TSNode body;
    TSNode function;                                 // Inner callable, without decorators or a variable binding.
    TSNode parameters;                               // Parameter list of the native function declarator.
    std::span<const TSNode> equations {};            // Consecutive Haskell equations, including the first.
    TSNode node {};                                  // Syntax node for the reported range, including any wrapper.
    std::span<const qsizetype> unnamedNamespaces {}; // Offsets in qualified, excluding unnamed types.

    // Offset of the local name in the normalized qualified spelling (UTF-16).
    qsizetype localOffset() const;
};
using DeclarationVisitor = std::function<bool(const Declaration&)>;
// C and C++ parameters written as function declarations bind a function pointer.
TSNode nativeBinding(TSNode declarator, bool parameter);
// An optional filter runs before rendering the signature and never prunes children.
// Returns the first extraction issue, or an empty string on success.
QString visitDeclarations(
    TSNode root,
    QByteArrayView source,
    const QJsonObject& arguments,
    const SearchStop& stop,
    const DeclarationVisitor& visit,
    const DeclarationVisitor& filter = {});

QJsonObject fileSkeleton(TSNode root, QByteArrayView source, const QJsonObject& arguments, const SearchStop& stop);
} // namespace treemcp

#endif // TREEMCP_FILESKELETON_HPP
