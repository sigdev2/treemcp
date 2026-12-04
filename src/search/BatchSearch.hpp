#ifndef TREEMCP_BATCHSEARCH_HPP
#define TREEMCP_BATCHSEARCH_HPP

#include "SingleFile.hpp"

#include "SearchStop.hpp"

namespace treemcp {

class Scheduler;
class FileJobs;
struct PreparedGlobs;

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
