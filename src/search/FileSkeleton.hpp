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
bool visitFunctions(
    TSNode root,
    QByteArrayView source,
    const QJsonObject& arguments,
    const SearchStop& stop,
    const FunctionVisitor& visit);

QJsonObject fileSkeleton(TSNode root, QByteArrayView source, const QJsonObject& arguments, const SearchStop& stop);
} // namespace treemcp

#endif // TREEMCP_FILESKELETON_HPP
