#ifndef TREEMCP_SEARCHPLAN_HPP
#define TREEMCP_SEARCHPLAN_HPP

#include <QJsonObject>
#include <QStringList>

namespace treemcp {
struct Workspace;
struct SearchStop;

namespace SearchPlan {

QStringList operations();
QJsonObject failure(const QString& status, const QString& message);
// Normalize once, before worker admission. A nonempty reply ends the request.
QJsonObject prepare(QJsonObject& arguments, int batchLimit);
// Only a dry run can omit the workspace.
QJsonObject execute(const QJsonObject& plan, const Workspace* workspace, const SearchStop& stop);

} // namespace SearchPlan
} // namespace treemcp

#endif // TREEMCP_SEARCHPLAN_HPP
