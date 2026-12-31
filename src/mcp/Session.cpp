#include "Session.hpp"
#include "SearchProfile.hpp"

#include "SearchCatalog.hpp"
#include "Tools.hpp"

#include <algorithm>
#include <QJsonArray>
#include <QScopeGuard>
#include <QUuid>

#ifndef Q_OS_WIN
#include <sys/resource.h>
#endif

#include "treemcp/Version.hpp"

namespace treemcp {
namespace {

constexpr qsizetype MAX_SESSION_REQUESTS = 16384;
constexpr auto COMPLETION_POLL = std::chrono::milliseconds(50);
constexpr auto WORKSPACE_CHECK_BUDGET = std::chrono::seconds(5);
constexpr qsizetype MAX_SESSION_PROJECTS = 64;

QJsonObject internalError(const QJsonValue& id)
{
    return JsonRpc::error(id, -32603, QStringLiteral("Internal tool execution error"));
}

QJsonObject invalidWorkspaceId(const QJsonValue& id)
{
    return Tools::toolError(
        id,
        QStringLiteral("Unknown or stale workspaceId. Call check_workspace again."),
        QStringLiteral("invalid_workspace_id"));
}

} // namespace

Session::Session(
    const Workspace& searchWorkspace,
    int workers,
    ReplyWriter writer,
    int maxBatchQueries,
    std::function<void()> onTransportFailure,
    std::function<void(const QJsonValue&)> beforeCompletionPost,
    WorkspaceMode mode,
    std::function<qsizetype()> availableOutput) :
        workspace(searchWorkspace),
        workspaceMode(mode),
        catalog(maxBatchQueries, mode, searchWorkspace.maxFileBytes),
        maxRequests(std::max(32, 4 * workers) + workers),
        publish(std::move(writer)),
        outputCapacity(std::move(availableOutput)),
        failTransport(std::move(onTransportFailure)),
        beforePost(std::move(beforeCompletionPost)),
        scheduler(workers)
{
#ifndef Q_OS_WIN
    struct rlimit limit {};
    if (getrlimit(RLIMIT_NOFILE, &limit) == 0 && limit.rlim_cur < 1024) {
        // Leave room for stdio, Qt, the startup root and a file/parent pair
        // per shared file worker. Each request accounts for its own walk.
        availableDescriptors = static_cast<qsizetype>(limit.rlim_cur) - 16 - 2 * workers;
    }
#endif
    expiryIds.reserve(static_cast<size_t>(maxRequests));
    deadlines.setSingleShot(true);
    deadlines.setTimerType(Qt::PreciseTimer);
    connect(&deadlines, &QTimer::timeout, this, &Session::expire);
}

Session::~Session()
{
    shutdown();
}

void Session::shutdown()
{
    if (closed) {
        return;
    }
    closed = true;
    deadlines.stop();
    {
        std::lock_guard lock(completionMutex);
        for (const auto& work : std::as_const(active)) {
            if (!work->finished) {
                work->cancelled.store(true);
            }
        }
    }
    for (auto it = active.cbegin(); it != active.cend(); ++it) {
        if (!it.value()->finalizingDeadline) {
            scheduler.remove(it.key());
        }
        if (it.value()->coordinator) {
            scheduler.cancelFiles(it.value()->files);
        }
    }
    for (auto* coordinator : { &batchCoordinator, &structuralCoordinator }) {
        if (coordinator->joinable()) {
            coordinator->join();
        }
    }
    scheduler.shutdown();
    while (!active.isEmpty()) {
        const auto id = active.cbegin().key();
        complete(id);
    }
    projects.clear();
}

void Session::forget(const QJsonValue& id)
{
    if (const auto work = active.take(id)) {
        admittedCost -= work->resources.cost;
        reservedOutput -= work->resources.outputBytes;
        availableDescriptors += work->resources.descriptors;
    }
    if (active.isEmpty()) {
        deadlines.stop();
    }
}

void Session::cancel(const QJsonValue& id)
{
    const auto work = active.value(id);
    if (!work) {
        return;
    }
#ifdef TREEMCP_SEARCH_PROFILE
    const auto cancelledAt = Clock::now();
#endif
    work->cancelled.store(true);
    if (work->coordinator) {
        scheduler.cancelFiles(work->files);
    } else if (scheduler.remove(id)) {
        forget(id);
#ifdef TREEMCP_SEARCH_PROFILE
        SearchProfile::event(id, "released", Clock::now());
#endif
    }
#ifdef TREEMCP_SEARCH_PROFILE
    SearchProfile::event(id, "cancel", cancelledAt);
#endif
}

void Session::complete(const QJsonValue& id)
{
    const auto work = active.value(id);
    if (!work) {
        return;
    }
    QByteArray wire;
    QJsonObject batchData;
    std::optional<ProjectResolution> projectCheck;
    QString staleWorkspaceId;
    bool failed;
    {
        std::lock_guard lock(completionMutex);
        wire = std::move(work->wire);
        batchData = std::move(work->batchData);
        projectCheck = std::move(work->projectCheck);
        staleWorkspaceId = std::move(work->staleWorkspaceId);
        failed = work->failed;
        work->notificationFailed = false;
#ifdef TREEMCP_SEARCH_PROFILE
        readyBytes -= wire.size();
        SearchProfile::bufferBytes("readyBytes", readyBytes);
#endif
    }
    if (work->coordinator && work->coordinator->joinable()) {
        work->coordinator->join();
        scheduler.reserveWorkerForSingles(false);
    }
    const bool expired =
        Clock::now() >= work->deadline && !batchData.value("deadlineExceeded").toBool() && !work->finalizingDeadline;
    if (expired && !closed && !work->cancelled.load() && !failed && batchData.contains("items")) {
        // Keep the batch admission slot until publication. Drop the old line before
        // a worker serializes the retained matches with their final flags.
        wire.clear();
        work->coordinator = nullptr;
        work->finalizingDeadline = true;
        try {
            scheduler.submit(id, [this, id, work, data = std::move(batchData)]() mutable {
                try {
                    QByteArray line;
                    if (!work->cancelled.load()) {
                        line = Tools::wireLine(Tools::batchDeadlineReply(id, std::move(data)), true);
                    }
                    storeReply(*work, std::move(line));
                } catch (...) {
                    std::lock_guard lock(completionMutex);
                    work->failed = true;
                }
                postCompletion(id, work);
            });
            return;
        } catch (const std::bad_alloc&) {
            failed = true;
        }
    }
    forget(id);
    if (!staleWorkspaceId.isEmpty()) {
        projects.remove(staleWorkspaceId);
    }
#ifdef TREEMCP_SEARCH_PROFILE
    SearchProfile::event(id, "released", Clock::now());
#endif
    if (work->cancelled.load()) {
        return;
    }
    if (failed) {
        publishInternalError(id);
        return;
    }
    try {
        if (projectCheck) {
            finishProjectCheck(id, std::move(*projectCheck), *work);
        } else if (!wire.isEmpty()) {
            if (expired) {
                wire = Tools::wireLine(
                    work->planned ? Tools::planDeadline(id) : Tools::batchDeadlineReply(id, std::move(batchData)));
            }
            publish(std::move(wire));
        }
    } catch (const std::bad_alloc&) {
        publishInternalError(id);
    }
}

QJsonObject Session::finishProjectCheck(const QJsonValue& id, ProjectResolution result, const Work& work)
{
    const auto deliver = [&](QJsonObject reply) {
        // Drop an unregistered directory handle before the client sees the reply.
        result.emplace<std::monostate>();
        if (publish) {
            publish(Tools::wireLine(reply));
        }
        return reply;
    };
    if (Clock::now() >= work.deadline) {
        return deliver(Tools::deadlineReply(id));
    }
    if (const auto* error = std::get_if<ProjectOpenError>(&result)) {
        return deliver(Tools::toolError(id, error->message));
    }
    if (std::holds_alternative<std::monostate>(result)) {
        return deliver(Tools::dataReply(id, { { "matches", false } }));
    }
    auto& candidate = std::get<ProjectWorkspace>(result);
    const auto match = [&](const QString& workspaceId) {
        return Tools::dataReply(id, { { "matches", true }, { "workspaceId", workspaceId } });
    };
    QString supersededId;
    for (auto it = projects.cbegin(); it != projects.cend(); ++it) {
        if (it->project->relativePath != candidate.relativePath) {
            continue;
        }
        if (it->project->lineage == candidate.lineage) {
            return deliver(match(it.key()));
        }
        // Only supersede registrations that predate the filesystem check. Queue time
        // counts against the deadline but says nothing about the observed directory.
        if (it->registeredAt >= work.checkStarted) {
            return deliver(Tools::toolError(id, QStringLiteral("Project directory changed during workspace check")));
        }
        supersededId = it.key();
        break;
    }
    if (supersededId.isEmpty() && projects.size() >= MAX_SESSION_PROJECTS) {
        return deliver(Tools::toolError(
            id,
            QStringLiteral("Workspace registry at capacity. Use release_workspace to free a slot.")));
    }

    const auto workspaceId = QUuid::createUuid().toString(QUuid::WithoutBraces);
    auto reply = match(workspaceId);
    auto line = publish ? Tools::wireLine(reply) : QByteArray {};
    auto registered = std::make_shared<ProjectWorkspace>(std::move(candidate));
    projects.insert(workspaceId, { std::move(registered), Clock::now() });
    auto rollback = qScopeGuard([&] { projects.remove(workspaceId); });
    if (Clock::now() >= work.deadline) {
        return deliver(Tools::deadlineReply(id));
    }
    if (publish) {
        publish(std::move(line));
    }
    rollback.dismiss();
    if (!supersededId.isEmpty()) {
        projects.remove(supersededId);
    }
    return reply;
}

void Session::publishInternalError(const QJsonValue& id)
{
    try {
        publish(Tools::wireLine(internalError(id)));
    } catch (const std::bad_alloc&) {
        if (failTransport) {
            failTransport();
        }
    }
}

void Session::expire()
{
    const auto now = Clock::now();
    auto next = now + COMPLETION_POLL;
    // complete() and forget() can invalidate QHash iterators. Snapshot into the
    // admission-sized buffer even when a worker could not allocate its Qt event.
    expiryIds.clear();
    for (auto it = active.cbegin(); it != active.cend(); ++it) {
        expiryIds.push_back(it.key());
    }
    for (const auto& id : expiryIds) {
        const auto work = active.value(id);
        bool notificationFailed;
        {
            std::lock_guard lock(completionMutex);
            notificationFailed = work->notificationFailed;
        }
        if (notificationFailed) {
            complete(id);
            continue;
        }
        if (now < work->deadline) {
            next = std::min(next, work->deadline);
            continue;
        }
        if (!work->cancelled.load() && !work->deadlineSignalled && !work->finalizingDeadline) {
            work->deadlineSignalled = true;
#ifdef TREEMCP_SEARCH_PROFILE
            SearchProfile::event(id, "deadline", now);
#endif
            if (work->coordinator) {
                scheduler.cancelFiles(work->files);
            } else if (scheduler.remove(id)) {
                forget(id);
#ifdef TREEMCP_SEARCH_PROFILE
                SearchProfile::event(id, "released", Clock::now());
#endif
                try {
                    publish(Tools::wireLine(work->planned ? Tools::planDeadline(id) : Tools::deadlineReply(id)));
                } catch (const std::bad_alloc&) {
                    publishInternalError(id);
                }
                continue;
            }
        }
    }
    expiryIds.clear();
    if (!active.isEmpty()) {
        // Recover from a failed Qt event allocation even for requests with a long deadline.
        deadlines.start(std::chrono::ceil<std::chrono::milliseconds>(next - now));
    }
}

Session::Resources Session::estimate(const QString& name, const QJsonObject& args, qsizetype frameBytes) const
{
    const bool batch = name == "batch_search";
    const auto planned = name == "symbol_search" ? SearchCatalog::work(args) : SearchCatalog::Work {};
    const bool checking = name == "check_workspace";
    // Workers own the parse buffers. Queued calls retain the normalized arguments.
    const bool scoped = args.contains("paths");
    const bool sourceFile = planned.files || scoped || args.contains("path");
    const int extraBlocks = sourceFile ? static_cast<int>((workspace.maxFileBytes - 1) / MAX_FILE_BYTES) : 0;
    const int weight = planned.cost             ? planned.cost
        : batch                                 ? 6 + static_cast<int>(args.value("queries").toArray().size())
        : scoped                                ? 4
        : sourceFile || args.contains("source") ? 2
                                                : 1;
    const int cost = weight + extraBlocks + static_cast<int>(frameBytes / 65536);
    const qsizetype outputBytes = batch ? args.value("maxResponseBytes").toInt()
        : checking                      ? 64 * 1024
                                        : Tools::MAX_RESPONSE_BYTES;
    // Two streaming levels, a pinned project, the current directory, rule
    // files and transient descriptors for checked opens or a read retry.
    const int descriptors = checking ? 5 : sourceFile ? 12 : 0;
    return { cost, outputBytes, descriptors, planned.graph };
}

std::optional<QJsonObject> Session::schedule(
    const QJsonValue& id,
    const QString& name,
    const QJsonObject& args,
    Clock::time_point received,
    qsizetype frameBytes)
{
    const auto workspaceId = args.value("workspaceId").toString();
    if (name == "release_workspace") {
        if (!projects.remove(workspaceId)) {
            return invalidWorkspaceId(id);
        }
        return Tools::dataReply(id, { { "released", true } });
    }
    const auto resources = estimate(name, args, frameBytes);
    if (resources.graph &&
        std::any_of(active.cbegin(), active.cend(), [](const auto& work) { return work->resources.graph; }))
    {
        return JsonRpc::error(id, -32001, QStringLiteral("Call graph already at capacity"));
    }
    const bool checking = name == "check_workspace";
    const auto deadline =
        received + (checking ? WORKSPACE_CHECK_BUDGET : std::chrono::milliseconds(args.value("deadlineMs").toInt()));
    const auto project = projects.value(workspaceId).project;
    if (!workspaceId.isEmpty() && !project) {
        return invalidWorkspaceId(id);
    }
    if (name != "batch_search" && Clock::now() >= deadline) {
        return name == "symbol_search" ? Tools::planDeadline(id) : Tools::deadlineReply(id);
    }
    if (resources.descriptors && projects.size() + resources.descriptors > availableDescriptors) {
        return JsonRpc::error(id, -32001, QStringLiteral("Workspace file descriptor budget at capacity"));
    }
    if (closed || active.size() >= maxRequests || resources.cost + admittedCost > 4 * maxRequests ||
        (outputCapacity && reservedOutput + resources.outputBytes > outputCapacity()))
    {
        return JsonRpc::error(id, -32001, QStringLiteral("Search scheduler at capacity"));
    }

    const ToolCall call { id, name, args, project };
    auto work = std::make_shared<Work>();
    work->deadline = deadline;
    work->resources = resources;
    work->planned = name == "symbol_search";
    if (!publish) {
        return runInline(call, *work);
    }
    reserve(id, work);
    return launch(call, work);
}

ProjectResolution Session::checkProject(const ToolCall& call, Work& work)
{
    const SearchStop stop { work.cancelled, work.deadline };
    work.checkStarted = Clock::now();
    return resolveProject(workspace, workspaceMode, call.args.value("projectRoot").toString(), [&] {
        return stop.requested();
    });
}

QJsonObject Session::executeCall(const ToolCall& call, Work& work, FileJobs* files, QString& staleId, QByteArray* wire)
{
    const auto& [id, name, args, project] = call;
    const SearchStop stop { work.cancelled, work.deadline };
    if (work.planned && !args.value("dryRun").toBool()) {
        // Resolve and pin the requested directory for this call only.
        // A mismatch never opens the requested root outside the server.
        const auto selected = checkProject(call, work);
        if (const auto* current = std::get_if<ProjectWorkspace>(&selected)) {
            return Tools::execute(id, name, args, current->workspace, stop, scheduler, files, wire);
        }
        const auto* error = std::get_if<ProjectOpenError>(&selected);
        auto reply = error
            ? Tools::toolError(id, error->message)
            : Tools::dataReply(
                  id,
                  { { "status", "projectMismatch" }, { "next", "selectProject" }, { "absenceSupported", false } });
        if (wire) {
            *wire = Tools::wireLine(reply, true);
        }
        return reply;
    }
    if (project && !stop.requested()) {
        const auto current = openProject(workspace, project->relativePath, [&] { return stop.requested(); });
        QJsonObject error;
        if (!stop.requested()) {
            if (const auto* failure = std::get_if<ProjectOpenError>(&current); failure && !failure->invalidates) {
                error = Tools::toolError(id, failure->message);
            } else if (const auto* opened = std::get_if<ProjectWorkspace>(&current);
                       !opened || opened->lineage != project->lineage)
            {
                staleId = args.value("workspaceId").toString();
                error = invalidWorkspaceId(id);
            }
        }
        if (!error.isEmpty()) {
            if (wire && !work.cancelled.load()) {
                *wire = Tools::wireLine(error, true);
            }
            return error;
        }
    }
    return Tools::execute(id, name, args, project ? project->workspace : workspace, stop, scheduler, files, wire);
}

QJsonObject Session::runInline(const ToolCall& call, Work& work)
{
    try {
        if (call.name == "check_workspace") {
            return finishProjectCheck(call.id, checkProject(call, work), work);
        }
        QString staleId;
        auto reply = executeCall(call, work, &work.files, staleId, nullptr);
        if (!staleId.isEmpty()) {
            projects.remove(staleId);
        }
        return reply;
    } catch (...) {
        return internalError(call.id);
    }
}

void Session::reserve(const QJsonValue& id, const std::shared_ptr<Work>& work)
{
#ifdef TREEMCP_SEARCH_PROFILE
    SearchProfile::event(id, "admitted", Clock::now());
#endif
    active.insert(id, work);
    admittedCost += work->resources.cost;
    reservedOutput += work->resources.outputBytes;
    availableDescriptors -= work->resources.descriptors;
    const auto remaining = std::max(
        std::chrono::milliseconds::zero(),
        std::chrono::ceil<std::chrono::milliseconds>(work->deadline - Clock::now()));
    const auto delay = std::min(remaining, COMPLETION_POLL);
    if (!deadlines.isActive() || delay < std::chrono::milliseconds(deadlines.remainingTime())) {
        deadlines.start(delay);
    }
}

void Session::runWorker(const ToolCall& call, const std::shared_ptr<Work>& work)
{
#ifdef TREEMCP_SEARCH_PROFILE
    SearchProfile::event(call.id, "dequeued", Clock::now());
#endif
    try {
        if (call.name == "check_workspace") {
            auto result = checkProject(call, *work);
            std::lock_guard lock(completionMutex);
            work->projectCheck.emplace(std::move(result));
            work->finished = true;
        } else {
            QByteArray wire;
            QString staleId;
            auto reply = executeCall(call, *work, work->coordinator ? &work->files : nullptr, staleId, &wire);
            auto batchData = call.name == "batch_search"
                ? reply.value("result").toObject().value("structuredContent").toObject()
                : QJsonObject {};
            storeReply(*work, std::move(wire), std::move(batchData), std::move(staleId));
        }
    } catch (...) {
        std::lock_guard lock(completionMutex);
        work->failed = true;
        work->finished = true;
    }
#ifdef TREEMCP_SEARCH_PROFILE
    SearchProfile::event(call.id, "replyReady", Clock::now());
#endif
    postCompletion(call.id, work);
}

std::optional<QJsonObject> Session::launch(const ToolCall& call, const std::shared_ptr<Work>& work)
{
    const auto& id = call.id;
    const bool batch = call.name == "batch_search";
    auto run = [this, call, work] { runWorker(call, work); };
    if (batch) {
        work->coordinator = &batchCoordinator;
    } else if (
        call.name == "structural_search" && call.args.contains("paths") && scheduler.workerCount() > 1 &&
        !structuralCoordinator.joinable())
    {
        work->coordinator = &structuralCoordinator;
    }
    if (work->coordinator) {
        const bool competing = batch ? structuralCoordinator.joinable() : batchCoordinator.joinable();
        if (competing) {
            scheduler.reserveWorkerForSingles(true);
        }
        auto restore = qScopeGuard([&] {
            if (competing) {
                scheduler.reserveWorkerForSingles(false);
            }
        });
        try {
            *work->coordinator = std::thread(run);
            restore.dismiss();
            return std::nullopt;
        } catch (const std::system_error&) {
            if (batch) {
                forget(id);
                return JsonRpc::error(id, -32001, QStringLiteral("Batch coordinator unavailable"));
            }
            work->coordinator = nullptr;
        } catch (...) {
            forget(id);
            return internalError(id);
        }
    }
    try {
        scheduler.submit(id, std::move(run));
    } catch (...) {
        forget(id);
        return internalError(id);
    }
    return std::nullopt;
}

void Session::storeReply(Work& work, QByteArray wire, QJsonObject batchData, QString staleWorkspaceId)
{
    std::lock_guard lock(completionMutex);
    work.wire = std::move(wire);
    work.batchData = std::move(batchData);
    work.staleWorkspaceId = std::move(staleWorkspaceId);
    work.finished = true;
#ifdef TREEMCP_SEARCH_PROFILE
    readyBytes += work.wire.size();
    SearchProfile::bufferBytes("readyBytes", readyBytes);
#endif
}

void Session::postCompletion(const QJsonValue& id, const std::shared_ptr<Work>& work)
{
    try {
        if (beforePost) {
            beforePost(id);
        }
        if (QMetaObject::invokeMethod(
                this,
                [this, id] { complete(id); },
                Qt::QueuedConnection))
        {
            return;
        }
    } catch (const std::bad_alloc&) {
    }
    std::lock_guard lock(completionMutex);
    work->notificationFailed = true;
}

std::optional<QJsonObject> Session::handle(QByteArrayView frame, Clock::time_point inputArrived)
{
    const auto received = inputArrived == Clock::time_point {} ? Clock::now() : inputArrived;
#ifdef TREEMCP_SEARCH_PROFILE
    const auto handling = Clock::now();
#endif
    const auto decoded = JsonRpc::decode(frame);
    if (const auto* request = std::get_if<JsonRpc::Request>(&decoded)) {
#ifdef TREEMCP_SEARCH_PROFILE
        if (request->method == "ping" && inputArrived != Clock::time_point {}) {
            SearchProfile::event(request->id, "pingInput", inputArrived);
        }
        if (request->method == "ping") {
            SearchProfile::event(request->id, "pingReceived", handling);
        }
#endif
        return dispatch(*request, received, frame.size());
    }
    if (const auto* reply = std::get_if<QJsonObject>(&decoded)) {
        if (auto failure = reserveId(reply->value("id"))) {
            return failure;
        }
        return *reply;
    }
    return std::nullopt;
}

std::optional<QJsonObject> Session::reserveId(const QJsonValue& id)
{
    if (id.isUndefined()) {
        return std::nullopt;
    }
    if (usedIds.contains(id)) {
        return JsonRpc::error(id, -32600, QStringLiteral("Request ID already used in this session"));
    }
    if (usedIds.size() >= MAX_SESSION_REQUESTS) {
        return JsonRpc::error(id, -32001, QStringLiteral("Session request limit reached. Start a new session."));
    }
    // A string value extracted from a JSON object can share the entire request container.
    usedIds.insert(id.isString() ? QJsonValue(id.toString()) : id);
    return std::nullopt;
}

std::optional<QJsonObject>
    Session::dispatch(const JsonRpc::Request& request, Clock::time_point received, qsizetype frameBytes)
{
    const QJsonValue& id = request.id;
    const QJsonObject params = request.params.toObject();
    const bool validParams = (request.params.isUndefined() || request.params.isObject()) &&
        (!params.contains("_meta") || params.value("_meta").isObject());
    if (id.isUndefined()) {
        if (validParams && request.method == "notifications/initialized" && phase == Phase::AwaitInitialized) {
            phase = Phase::Ready;
        }
        if (validParams && request.method == "notifications/cancelled") {
            cancel(params.value("requestId"));
        }
        return std::nullopt;
    }
    if (auto failure = reserveId(id)) {
        return failure;
    }
    if (!validParams) {
        return JsonRpc::error(id, -32602, QStringLiteral("Expected an object for params and optional _meta"));
    }
    if (request.method == "ping") {
        return JsonRpc::success(id, {});
    }
    if (request.method == "initialize") {
        return initialize(id, params);
    }
    if (phase != Phase::Ready) {
        return JsonRpc::error(id, -32002, QStringLiteral("Complete initialization first"));
    }
    if ((request.method == "tools/list" || request.method == "tools/call") && outputCapacity &&
        reservedOutput + 64 * 1024 > outputCapacity())
    {
        return JsonRpc::error(id, -32001, QStringLiteral("Output queue at capacity"));
    }
    if (request.method == "tools/list") {
        return catalog.list(id, params);
    }
    if (request.method == "tools/call") {
        // Reject a second batch before walking its argument arrays. The slot
        // stays occupied while a worker encodes the final deadline flags.
        if (params.value("name") == "batch_search" &&
            std::any_of(active.cbegin(), active.cend(), [&](const auto& requestWork) {
                return requestWork->coordinator == &batchCoordinator || requestWork->finalizingDeadline;
            }))
        {
            return JsonRpc::error(id, -32001, QStringLiteral("Search scheduler at capacity"));
        }
        return catalog.call(id, params, [&](const QString& name, const QJsonObject& args) {
            return schedule(id, name, args, received, frameBytes);
        });
    }
    return JsonRpc::error(id, -32601, QStringLiteral("Method not found"));
}

QJsonObject Session::initialize(const QJsonValue& id, const QJsonObject& params)
{
    if (phase != Phase::AwaitInitialize) {
        return JsonRpc::error(id, -32600, QStringLiteral("Session already initialized"));
    }
    const QJsonObject clientInfo = params.value("clientInfo").toObject();
    if (!params.value("protocolVersion").isString() || !params.value("capabilities").isObject() ||
        !clientInfo.value("name").isString() || !clientInfo.value("version").isString())
    {
        return JsonRpc::error(
            id,
            -32602,
            QStringLiteral("Expected protocolVersion, capabilities and clientInfo with name and version"));
    }
    phase = Phase::AwaitInitialized;
    return JsonRpc::success(
        id,
        { { "protocolVersion", "2025-11-25" },
          { "capabilities", QJsonObject { { "tools", QJsonObject {} } } },
          { "serverInfo", QJsonObject { { "name", "treemcp" }, { "version", QString::fromLatin1(VERSION) } } } });
}

} // namespace treemcp
