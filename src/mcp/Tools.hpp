#ifndef TREEMCP_TOOLS_HPP
#define TREEMCP_TOOLS_HPP

#include <functional>
#include <optional>
#include <QJsonArray>
#include <QJsonObject>

namespace treemcp {
struct Workspace;
enum class WorkspaceMode;
struct SearchStop;
class Scheduler;
class FileJobs;
} // namespace treemcp

namespace treemcp::Tools {

QJsonObject dataReply(const QJsonValue& id, const QJsonObject& data);
QJsonObject toolError(const QJsonValue& id, const QString& message, const QString& code = {});
QJsonObject planDeadline(const QJsonValue& id);
QJsonObject deadlineReply(const QJsonValue& id, const QJsonObject& reply = {});
QJsonObject batchDeadlineReply(const QJsonValue& id, QJsonObject data);
QByteArray wireLine(const QJsonObject& reply, bool preparedInWorker = false);
inline constexpr int DEFAULT_BATCH_QUERIES = 16;
inline constexpr int MAX_BATCH_QUERIES = 64;
inline constexpr qsizetype MAX_RESPONSE_BYTES = 1024 * 1024;

class Catalog {
public:
    Catalog();
    // A catalog without a workspace mode is used by the one-shot CLI.
    Catalog(int maxBatchQueries, std::optional<WorkspaceMode> mode, qsizetype maxFileBytes);
    using Runner = std::function<std::optional<QJsonObject>(const QString&, const QJsonObject&)>;
    QJsonObject list(const QJsonValue& id, const QJsonObject& params) const;
    std::optional<QJsonObject> call(const QJsonValue& id, const QJsonObject& params, const Runner& run) const;

private:
    std::optional<WorkspaceMode> workspaceMode;
    int batchLimit;
    QJsonArray tools;
};
QJsonObject execute(
    const QJsonValue& id,
    const QString& name,
    const QJsonObject& arguments,
    const Workspace& workspace,
    const SearchStop& stop,
    Scheduler& scheduler,
    FileJobs* files,
    QByteArray* prepared = nullptr);

} // namespace treemcp::Tools
#endif // TREEMCP_TOOLS_HPP
