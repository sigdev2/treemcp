#ifndef TREEMCP_FILEGROUP_HPP
#define TREEMCP_FILEGROUP_HPP

#include <QJsonObject>

namespace treemcp {
struct Workspace;
struct SearchStop;

namespace FileGroup {
// All selectors and IDs must be normalized before admission.
QJsonObject execute(const QJsonObject& plan, const Workspace& workspace, const SearchStop& stop);
} // namespace FileGroup
} // namespace treemcp
#endif // TREEMCP_FILEGROUP_HPP
