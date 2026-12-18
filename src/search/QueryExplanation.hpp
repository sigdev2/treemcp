#ifndef TREEMCP_QUERYEXPLANATION_HPP
#define TREEMCP_QUERYEXPLANATION_HPP

#include <QJsonObject>
#include <tree_sitter/api.h>

namespace treemcp {
struct SearchStop;

// The caller owns the validated query and the exact UTF-8 query text.
QJsonObject queryExplanation(const TSQuery* query, QByteArrayView source, const SearchStop& stop);

} // namespace treemcp
#endif // TREEMCP_QUERYEXPLANATION_HPP
