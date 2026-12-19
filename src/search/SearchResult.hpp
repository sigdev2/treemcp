#ifndef TREEMCP_SEARCHRESULT_HPP
#define TREEMCP_SEARCHRESULT_HPP

#include "SearchCatalog.hpp"

#include <QJsonObject>

namespace treemcp::SearchResult {
QJsonObject result(const QString& status, const QString& next);
QString statusFor(bool partial, bool clipped, bool empty);
QJsonObject finish(const QJsonObject& plan, QJsonObject data, SearchCatalog::Operation operation);
} // namespace treemcp::SearchResult

#endif // TREEMCP_SEARCHRESULT_HPP
