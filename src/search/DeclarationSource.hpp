#ifndef TREEMCP_DECLARATIONSOURCE_HPP
#define TREEMCP_DECLARATIONSOURCE_HPP

#include <QJsonObject>
#include <tree_sitter/api.h>

namespace treemcp {
struct SearchStop;

// All selectors refer to the same file and grammar. Each result owns its bounded text.
QList<QJsonObject> declarationSources(
    TSNode root,
    const QByteArray& bytes,
    const QList<QJsonObject>& selectors,
    int maxTextBytes,
    const SearchStop& stop);
} // namespace treemcp
#endif // TREEMCP_DECLARATIONSOURCE_HPP
