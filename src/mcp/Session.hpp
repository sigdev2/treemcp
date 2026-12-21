#ifndef TREEMCP_SESSION_HPP
#define TREEMCP_SESSION_HPP

#include "JsonRpc.hpp"
#include "Scheduler.hpp"
#include "Tools.hpp"
#include "Workspace.hpp"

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
        std::function<void(const QJsonValue&)> beforeCompletionPost = {},
        WorkspaceMode mode = WorkspaceMode::Project,
        std::function<qsizetype()> availableOutput = {});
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
    struct Resources {
        int cost;
        qsizetype outputBytes;
        int descriptors;
        bool graph;
    };

    // Captured by value. Workers never consult the session's project registry.
    struct ToolCall {
        QJsonValue id;
        QString name;
        QJsonObject args;
        std::shared_ptr<const ProjectWorkspace> project;
    };

    struct Work {
        std::atomic_bool cancelled = false;
        Clock::time_point deadline;
        Clock::time_point checkStarted;
        Resources resources;
        FileJobs files;
        std::thread* coordinator = nullptr;
        bool planned = false;
        bool deadlineSignalled = false;
        bool finalizingDeadline = false;
        // Completion state is guarded by completionMutex until workers join.
        QByteArray wire;
        QJsonObject batchData;
        std::optional<ProjectResolution> projectCheck;
        QString staleWorkspaceId;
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
        Clock::time_point received,
        qsizetype frameBytes);
    Resources estimate(const QString& name, const QJsonObject& args, qsizetype frameBytes) const;
    ProjectResolution checkProject(const ToolCall& call, Work& work);
    QJsonObject executeCall(const ToolCall& call, Work& work, FileJobs* files, QString& staleId, QByteArray* wire);
    QJsonObject runInline(const ToolCall& call, Work& work);
    void reserve(const QJsonValue& id, const std::shared_ptr<Work>& work);
    std::optional<QJsonObject> launch(const ToolCall& call, const std::shared_ptr<Work>& work);
    void runWorker(const ToolCall& call, const std::shared_ptr<Work>& work);
    void cancel(const QJsonValue& id);
    void complete(const QJsonValue& id);
    void storeReply(Work& work, QByteArray wire, QJsonObject batchData = {}, QString staleWorkspaceId = {});
    QJsonObject finishProjectCheck(const QJsonValue& id, ProjectResolution result, const Work& work);
    void postCompletion(const QJsonValue& id, const std::shared_ptr<Work>& work);
    void publishInternalError(const QJsonValue& id);
    void expire();
    void forget(const QJsonValue& id);

    QJsonObject initialize(const QJsonValue& id, const QJsonObject& params);

    const Workspace& workspace;
    const WorkspaceMode workspaceMode;
    const Tools::Catalog catalog;
    const int maxRequests;
    ReplyWriter publish;
    std::function<qsizetype()> outputCapacity;
    qsizetype reservedOutput = 0;
    qsizetype availableDescriptors = 1024;
    std::function<void()> failTransport;
    std::function<void(const QJsonValue&)> beforePost;
    Scheduler scheduler;
    bool closed = false;
    std::thread batchCoordinator;
    std::thread structuralCoordinator;
    struct Registration {
        std::shared_ptr<const ProjectWorkspace> project;
        Clock::time_point registeredAt;
    };
    QHash<QString, Registration> projects;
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
