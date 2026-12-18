#include "Session.hpp"
#include "StdioServer.hpp"
#include "Workspace.hpp"
#include "WorkspaceFilter.hpp"

#include <QCoreApplication>
#include <QEvent>
#include <QFile>
#include <QFileInfo>
#include <QJsonDocument>
#include <QSemaphore>
#include <tree_sitter/api.h>

#include <cstdlib>
#include <stdexcept>

namespace {

using namespace std::chrono_literals;
using Clock = std::chrono::steady_clock;
QByteArray mode;
QString directory;
std::atomic_bool entered = false;
std::atomic_int globPreparations = 0;
int idleTimerEvents = 0;
#ifdef TREEMCP_WRAP_QT_ARRAY
thread_local bool denyTimerArrays = false;
int faultedTimerPasses = 0;
#endif

void signal(const QString& name, const QByteArray& bytes = {})
{
    QFile file(directory + '/' + name);
    if (!file.open(QIODevice::WriteOnly) || file.write(bytes) != bytes.size()) {
        std::abort();
    }
}

void gate(const QString& enteredFile = QStringLiteral("entered"), const QString& releaseFile = QStringLiteral("release"))
{
    signal(enteredFile);
    const auto limit = Clock::now() + 8s;
    while (!QFileInfo::exists(directory + '/' + releaseFile)) {
        if (Clock::now() >= limit) {
            std::abort();
        }
        std::this_thread::sleep_for(2ms);
    }
}

class Application : public QCoreApplication {
public:
    using QCoreApplication::QCoreApplication;

    bool notify(QObject* receiver, QEvent* event) override
    {
        if (event->type() == QEvent::Timer && mode == "idle" && qobject_cast<QTimer*>(receiver)) {
            ++idleTimerEvents;
        }
#ifdef TREEMCP_WRAP_QT_ARRAY
        if (event->type() == QEvent::Timer && mode == "post-oom" && entered.load()) {
            denyTimerArrays = true;
            ++faultedTimerPasses;
            const bool handled = QCoreApplication::notify(receiver, event);
            denyTimerArrays = false;
            return handled;
        }
#endif
        if (event->type() == QEvent::MetaCall) {
            if (auto* session = dynamic_cast<treemcp::Session*>(receiver)) {
                if ((mode == "publish-deadline" || mode == "publish-cancel") && !entered.exchange(true)) {
                    gate();
                    if (mode == "publish-cancel") {
                        session->handle(R"({"jsonrpc":"2.0","method":"notifications/cancelled","params":{"requestId":2}})");
                    }
                }
            }
        }
        return QCoreApplication::notify(receiver, event);
    }
};

} // namespace

#ifdef TREEMCP_WRAP_QT_ARRAY
// Deny Qt container allocations from the linked application during the recovery
// timer. In particular, constructing QHash::keys() would fail before publication.
void* realArray(QArrayData**, qsizetype, qsizetype, qsizetype, QArrayData::AllocationOption)
    asm("__real__ZN10QArrayData8allocateEPPS_xxxNS_16AllocationOptionE");
void* wrapArray(QArrayData**, qsizetype, qsizetype, qsizetype, QArrayData::AllocationOption)
    asm("__wrap__ZN10QArrayData8allocateEPPS_xxxNS_16AllocationOptionE");
void* wrapArray(QArrayData** header, qsizetype size, qsizetype alignment, qsizetype capacity,
                QArrayData::AllocationOption option)
{
    if (denyTimerArrays) {
        *header = nullptr;
        return nullptr;
    }
    return realArray(header, size, alignment, capacity, option);
}
#endif

extern "C" {
TSQuery* __real_ts_query_new(const TSLanguage*, const char*, uint32_t, uint32_t*, TSQueryError*);
TSQuery* __wrap_ts_query_new(const TSLanguage*, const char*, uint32_t, uint32_t*, TSQueryError*);
}

TSQuery* __wrap_ts_query_new(
    const TSLanguage* language, const char* source, uint32_t length, uint32_t* offset, TSQueryError* error)
{
    if ((mode == "compile" || mode == "blocked-writer") && !entered.exchange(true)) {
        gate();
    } else if (mode == "compile-failure" && !entered.exchange(true)) {
        gate();
        throw std::bad_alloc();
    }
    return __real_ts_query_new(language, source, length, offset, error);
}

using Job = std::function<void()>;
void realSubmit(treemcp::Scheduler*, const QJsonValue&, Job)
    asm("__real__ZN7treemcp9Scheduler6submitERK10QJsonValueSt8functionIFvvEE");
void wrappedSubmit(treemcp::Scheduler*, const QJsonValue&, Job)
    asm("__wrap__ZN7treemcp9Scheduler6submitERK10QJsonValueSt8functionIFvvEE");

void wrappedSubmit(treemcp::Scheduler* scheduler, const QJsonValue& id, Job job)
{
    if (mode == "project-ready" && id == "before-check") {
        job = [run = std::move(job)] {
            gate();
            run();
        };
    }
    if (mode == "queued-final" && id == "block") {
        job = [run = std::move(job)] {
            gate(QStringLiteral("other-entered"), QStringLiteral("other-release"));
            run();
        };
    }
    realSubmit(scheduler, id, std::move(job));
    if (mode == "blocked-writer" && id == "expired") {
        signal(QStringLiteral("queued"));
    }
    if (mode == "queued-final" && id == 2) {
        signal(QStringLiteral("queued"));
    }
}

qsizetype realRead(const treemcp::WorkspaceNode*, char*, qsizetype) asm("__real__ZNK7treemcp13WorkspaceNode4readEPcx");
qsizetype wrappedRead(const treemcp::WorkspaceNode*, char*, qsizetype) asm("__wrap__ZNK7treemcp13WorkspaceNode4readEPcx");

qsizetype wrappedRead(const treemcp::WorkspaceNode* node, char* buffer, qsizetype size)
{
    if ((mode == "read" || mode == "file-failure" || mode == "project-read") && !entered.exchange(true)) {
        gate();
        if (mode == "file-failure") {
            throw std::runtime_error("test read failure");
        }
    }
    const auto count = realRead(node, buffer, size);
    if (mode == "file-failure" && count > 0 && QByteArrayView(buffer, count).startsWith("other_owner\n")) {
        gate(QStringLiteral("other-entered"), QStringLiteral("other-release"));
    }
    return count;
}

std::optional<treemcp::WorkspaceGlob> realGlob(QString) asm("__real__ZN7treemcp13WorkspaceGlob7compileE7QString");
std::optional<treemcp::WorkspaceGlob> wrappedGlob(QString) asm("__wrap__ZN7treemcp13WorkspaceGlob7compileE7QString");

std::optional<treemcp::WorkspaceGlob> wrappedGlob(QString pattern)
{
    if (mode == "glob-stop" && !entered.exchange(true)) {
        gate();
    }
    ++globPreparations;
    return realGlob(std::move(pattern));
}

int main(int argc, char** argv)
{
    Application app(argc, argv);
    const auto args = app.arguments();
    const treemcp::Workspace workspace { args.value(2), {} };
    mode = qgetenv("TREEMCP_TEST_GATE");
    directory = qEnvironmentVariable("TREEMCP_TEST_GATE_DIR");
    treemcp::StdioServer::Hooks hooks;
    if (mode == "project-ready") {
        hooks.beforeEnqueue = [](QByteArray& line) {
            const auto reply = QJsonDocument::fromJson(line).object();
            if (reply.value("id") == "register-oom" && reply.contains("result")) {
                throw std::bad_alloc();
            }
        };
        hooks.beforeCompletionPost = [](const QJsonValue& id) {
            if (id == "held-project") {
                gate();
            }
        };
        hooks.onEof = [] { signal(QStringLiteral("eof")); };
    }
    if (mode == "late-batch" || mode == "queued-final") {
        hooks.beforeCompletionPost = [](const QJsonValue& id) {
            if (id == 2) {
                if (!entered.exchange(true)) {
                    gate();
                } else {
                    gate(QStringLiteral("other-entered"), QStringLiteral("other-release"));
                }
            }
        };
        hooks.onEof = [] { signal(QStringLiteral("eof")); };
    }
    int attempts = 0;
    int writes = 0;
    QSemaphore writerWaiting;
    if (mode == "blocked-writer") {
        hooks.beforeWrite = [&writes] {
            if (++writes == 2) {
                gate(QStringLiteral("other-entered"), QStringLiteral("other-release"));
            }
        };
        hooks.beforeEnqueue = [](QByteArray& line) {
            const auto id = QJsonDocument::fromJson(line).object().value("id");
            if (id == "ready" || id == "expired" || id == "fence") {
                signal(id.toString());
            }
        };
    }
    if (mode == "reader-start-failure") {
        hooks.onWriterWaiting = [&] { writerWaiting.release(); };
        hooks.beforeReaderStart = [&] {
            if (!writerWaiting.tryAcquire(1, 5000)) {
                std::abort();
            }
            throw std::system_error(
                std::make_error_code(std::errc::resource_unavailable_try_again), "test reader start");
        };
    }
    if (mode == "post-failure" || mode == "post-oom" || mode == "ready-eof") {
        hooks.beforeCompletionPost = [](const QJsonValue& id) {
            if (id == 2) {
                gate();
                if (mode != "ready-eof") {
                    entered.store(true);
                    throw std::bad_alloc();
                }
            }
        };
    }
    if (mode == "post-failure" || mode == "ready-eof" || mode.startsWith("boundary-")) {
        hooks.onEof = [] { signal(QStringLiteral("eof")); };
    }
    if (mode.startsWith("queue-") || mode.startsWith("boundary-")) {
        hooks.onTransportFailure = [] { signal(QStringLiteral("transport-failed")); };
        hooks.beforeEnqueue = [&](QByteArray& line) {
            const auto id = QJsonDocument::fromJson(line).object().value("id");
            if (id.toString().startsWith(QStringLiteral("queue \"\n\u03c0"))) {
                if (++attempts % 2 == 1 || mode == "queue-fatal") {
                    throw std::bad_alloc();
                }
            } else if (mode.startsWith("boundary-") && (id == 2 || id == 3)) {
                const qsizetype size = 8 * 1024 * 1024 + (id == 3 && mode == "boundary-overflow" ? 1 : 0);
                line.chop(1);
                line.append(size - line.size() - 1, ' ');
                line.append('\n');
            }
        };
        if (mode.startsWith("boundary-")) {
            hooks.beforeWrite = [&] {
                if (++writes == 2) {
                    gate();
                }
            };
        }
    }
    const auto workspaceMode =
        mode.startsWith("project-") ? treemcp::WorkspaceMode::MultiProject : treemcp::WorkspaceMode::Project;
    const int result = treemcp::StdioServer::run(app, workspace, args.value(4).toInt(), 16, hooks, workspaceMode);
    if (mode == "idle" && idleTimerEvents != 0) {
        std::abort();
    }
#ifdef TREEMCP_WRAP_QT_ARRAY
    if (mode == "post-oom" && faultedTimerPasses == 0) {
        std::abort();
    }
#endif
    if (mode == "glob-stop" && globPreparations.load() != 1) {
        std::abort();
    }
    if (mode == "glob-count") {
        signal(QStringLiteral("glob-count"), QByteArray::number(globPreparations.load()));
    }
    if ((mode == "queue-fatal" && attempts != 2) || (mode == "queue-once" && attempts != 66)) {
        std::abort();
    }
    return result;
}
