#ifndef TREEMCP_SESSION_HPP
#define TREEMCP_SESSION_HPP

#include "JsonRpc.hpp"
#include "Scheduler.hpp"
#include "Tools.hpp"

#include <QHash>
#include <QObject>
#include <QSet>
#include <QTimer>

#include <atomic>
#include <functional>
#include <thread>
#include <vector>

#include <optional>

namespace treemcp {

struct Workspace;

/** @brief Owns the handshake and request ID history of one stdio connection on the main thread. */
class Session : public QObject {
public:
    using ReplyWriter = std::function<void(QByteArray)>;
    explicit Session(
        const Workspace& searchWorkspace,
        int workers = 1,
        ReplyWriter writer = {},
        int maxBatchQueries = Tools::DEFAULT_BATCH_QUERIES,
        std::function<void()> onTransportFailure = {},
        std::function<void(const QJsonValue&)> beforeCompletionPost = {});
    ~Session() override;
    void shutdown();
    std::optional<QJsonObject> handle(QByteArrayView frame, std::chrono::steady_clock::time_point inputArrived = {});

private:
    enum class Phase {
        AwaitInitialize,
        AwaitInitialized,
        Ready
    };

    using Clock = std::chrono::steady_clock;
    struct Work {
        std::atomic_bool cancelled = false;
        Clock::time_point deadline;
        int cost;
        FileJobs files;
        std::thread* coordinator = nullptr;
        bool deadlineSignalled = false;
        bool finalizingDeadline = false;
        // Completion state is guarded by completionMutex until workers join.
        QByteArray wire;
        QJsonObject batchData;
        bool finished = false;
        bool failed = false;
        bool notificationFailed = false;
    };
    std::optional<QJsonObject>
        dispatch(const JsonRpc::Request& request, Clock::time_point received, qsizetype frameBytes);
    std::optional<QJsonObject> reserveId(const QJsonValue& id);
    std::optional<QJsonObject> schedule(
        const QJsonValue& id,
        const QString& name,
        const QJsonObject& args,
        const PreparedGlobs& globs,
        Clock::time_point received,
        qsizetype frameBytes);
    void cancel(const QJsonValue& id);
    void complete(const QJsonValue& id);
    void storeReply(Work& work, QByteArray wire, QJsonObject batchData = {});
    void postCompletion(const QJsonValue& id, const std::shared_ptr<Work>& work);
    void publishInternalError(const QJsonValue& id);
    void expire();
    void forget(const QJsonValue& id);

    QJsonObject initialize(const QJsonValue& id, const QJsonObject& params);

    const Workspace& workspace;
    const Tools::Catalog catalog;
    const int maxRequests;
    ReplyWriter publish;
    std::function<void()> failTransport;
    std::function<void(const QJsonValue&)> beforePost;
    Scheduler scheduler;
    bool closed = false;
    std::thread batchCoordinator;
    std::thread structuralCoordinator;
    QHash<QJsonValue, std::shared_ptr<Work>> active;
    std::vector<QJsonValue> expiryIds;
    std::mutex completionMutex;
#ifdef TREEMCP_SEARCH_PROFILE
    qsizetype readyBytes = 0;
#endif
    QTimer deadlines;
    int admittedCost = 0;
    Phase phase = Phase::AwaitInitialize;
    QSet<QJsonValue> usedIds;
};

} // namespace treemcp

#endif // TREEMCP_SESSION_HPP
