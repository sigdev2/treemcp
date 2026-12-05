#ifndef TREEMCP_BATCHSEARCH_HPP
#define TREEMCP_BATCHSEARCH_HPP

#include "SingleFile.hpp"

#include "SearchStop.hpp"

#include <algorithm>

namespace treemcp {

class Scheduler;
class FileJobs;
struct PreparedGlobs;

constexpr std::chrono::steady_clock::time_point batchOutputDeadline(
    std::chrono::steady_clock::time_point searchDeadline,
    std::chrono::steady_clock::time_point started)
{
    return std::max(searchDeadline, started + std::chrono::milliseconds(5));
}

QString validateBatch(const QJsonObject& arguments, PreparedGlobs& globs);
SingleFile::Result batchSearch(
    const QJsonValue& id,
    const QJsonObject& arguments,
    const Workspace& workspace,
    const SearchStop& stop,
    Scheduler& scheduler,
    FileJobs& files,
    const PreparedGlobs& globs);

} // namespace treemcp
#endif // TREEMCP_BATCHSEARCH_HPP
