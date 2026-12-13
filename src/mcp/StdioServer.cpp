#include "StdioServer.hpp"

#include "Framer.hpp"
#include "SearchProfile.hpp"
#include "Session.hpp"
#include "StartThread.hpp"

#include <QAbstractEventDispatcher>
#include <QCoreApplication>
#include <QTimer>

#include <array>
#include <atomic>
#include <condition_variable>
#include <cstdio>
#include <deque>
#include <mutex>
#include <system_error>
#include <thread>

#ifdef Q_OS_WIN
#include <windows.h>
#else
#include <cerrno>
#include <csignal>
#include <pthread.h>
#include <unistd.h>
#endif

namespace treemcp::StdioServer {
namespace {

using Buffer = std::array<char, 8192>;
using namespace std::chrono_literals;

// Interrupt only the thread that owns the blocking native operation. Callers retry
// until it exits, covering an interrupt arriving just before the system call.
class IoThread {
public:
    void start(std::function<void()> run)
    {
        thread = startThread([&, run = std::move(run)] {
#ifdef Q_OS_WIN
            handle.store(OpenThread(THREAD_TERMINATE, FALSE, GetCurrentThreadId()));
            if (!handle.load()) {
                stopped.store(true);
            }
#else
            sigset_t signalSet;
            sigemptyset(&signalSet);
            sigaddset(&signalSet, SIGUSR1);
            pthread_sigmask(SIG_UNBLOCK, &signalSet, nullptr);
#endif
            run();
        });
    }

    void interrupt()
    {
        stopped.store(true);
        if (!joinable()) {
            return;
        }
#ifdef Q_OS_WIN
        if (const auto target = handle.load()) {
            CancelSynchronousIo(target);
        }
#else
        pthread_kill(thread.native_handle(), SIGUSR1);
#endif
    }

    bool joinable() const
    {
        return thread.joinable();
    }

    void join()
    {
        thread.join();
#ifdef Q_OS_WIN
        if (const auto target = handle.exchange(nullptr)) {
            CloseHandle(target);
        }
#endif
    }

    std::atomic_bool stopped = false;

private:
    std::jthread thread;
#ifdef Q_OS_WIN
    std::atomic<HANDLE> handle = nullptr;
#endif
};

qsizetype readInput(Buffer& buffer, const IoThread& reader)
{
    while (!reader.stopped.load()) {
#ifdef Q_OS_WIN
        DWORD count = 0;
        if (ReadFile(GetStdHandle(STD_INPUT_HANDLE), buffer.data(), static_cast<DWORD>(buffer.size()), &count, nullptr))
        {
            return count;
        }
        const DWORD error = GetLastError();
        return error == ERROR_BROKEN_PIPE || error == ERROR_HANDLE_EOF ? 0 : -1;
#else
        const auto count = read(STDIN_FILENO, buffer.data(), buffer.size());
        if (count >= 0 || errno != EINTR) {
            return count;
        }
#endif
    }
    return -1;
}

qsizetype writeChunk(QByteArrayView bytes, const IoThread& writer)
{
    bytes = bytes.first(std::min<qsizetype>(16384, bytes.size()));
    while (!writer.stopped.load()) {
#ifdef Q_OS_WIN
        DWORD count = 0;
        if (WriteFile(GetStdHandle(STD_OUTPUT_HANDLE), bytes.data(), static_cast<DWORD>(bytes.size()), &count, nullptr))
        {
            return count;
        }
        return -1;
#else
        const auto count = write(STDOUT_FILENO, bytes.data(), static_cast<size_t>(bytes.size()));
        if (count >= 0 || errno != EINTR) {
            return count;
        }
#endif
    }
    return -1;
}

class Output {
    static constexpr qsizetype LIMIT = 16 * 1024 * 1024;

public:
    qsizetype availableForTools()
    {
        // Keep space for ping, protocol errors and overload replies. Only the
        // session produces output, so the writer can only increase this space.
        std::lock_guard lock(mutex);
        return LIMIT - 2 * 1024 * 1024 - pendingBytes;
    }

    explicit Output(const std::function<void()>& onFailure, const Hooks& testHooks) :
            hooks(testHooks)
    {
        writer.start([this, onFailure] {
            std::unique_lock lock(mutex);
            for (;;) {
                if (!closing && lines.empty() && hooks.onWriterWaiting) {
                    hooks.onWriterWaiting();
                }
                changed.wait(lock, [&] { return closing || !lines.empty(); });
                if (lines.empty()) {
                    break;
                }
                const auto line = std::move(lines.front());
                lines.pop_front();
                QByteArrayView remaining(line);
#ifdef TREEMCP_SEARCH_PROFILE
                SearchProfile::bufferBytes("outputWriteStarted", remaining.size());
#endif
                if (hooks.beforeWrite) {
                    lock.unlock();
                    hooks.beforeWrite();
                    lock.lock();
                }
                while (!remaining.empty()) {
                    lock.unlock();
                    const auto count = writeChunk(remaining, writer);
                    lock.lock();
                    if (count <= 0) {
                        done = true;
                        failed = true;
                        changed.notify_all();
                        onFailure();
                        return;
                    }
                    remaining = remaining.sliced(count);
                    ++progress;
                    if (closing) {
                        changed.notify_all();
                    }
                }
                pendingBytes -= line.size();
#ifdef TREEMCP_SEARCH_PROFILE
                SearchProfile::bufferBytes("outputQueuedBytes", pendingBytes);
#endif
            }
            done = true;
            changed.notify_all();
        });
    }

    ~Output()
    {
        if (writer.joinable()) {
            finish();
        }
    }

    bool publish(QByteArray line)
    {
        if (hooks.beforeEnqueue) {
            hooks.beforeEnqueue(line);
        }
        std::lock_guard lock(mutex);
        // Includes the record currently being written.
        if (failed || pendingBytes + line.size() > LIMIT) {
            return false;
        }
        lines.push_back(std::move(line));
        pendingBytes += lines.back().size();
#ifdef TREEMCP_SEARCH_PROFILE
        SearchProfile::bufferBytes("outputQueuedBytes", pendingBytes);
#endif
        changed.notify_one();
        return true;
    }

    bool finish()
    {
        std::unique_lock lock(mutex);
        closing = true;
        changed.notify_all();
        while (!done) {
            const auto previous = progress;
            if (!changed.wait_for(lock, failed ? 20ms : 1000ms, [&] { return done || previous != progress; })) {
                failed = true;
                writer.interrupt();
            }
        }
        lock.unlock();
        writer.join();
        lines.clear();
        pendingBytes = 0;
#ifdef TREEMCP_SEARCH_PROFILE
        SearchProfile::bufferBytes("outputQueuedBytes", pendingBytes);
#endif
        return !failed;
    }

private:
    const Hooks& hooks;
    IoThread writer;
    std::mutex mutex;
    std::condition_variable changed;
    std::deque<QByteArray> lines;
    qsizetype pendingBytes = 0;
    quint64 progress = 0;
    bool closing = false;
    bool done = false;
    bool failed = false;
};

} // namespace

int run(
    QCoreApplication& application,
    const Workspace& workspace,
    int workers,
    int maxBatchQueries,
    const Hooks& hooks,
    WorkspaceMode mode)
try {
#ifndef Q_OS_WIN
    std::signal(SIGPIPE, SIG_IGN);
    struct sigaction action {};
    action.sa_handler = [](int) {};
    sigemptyset(&action.sa_mask);
    if (sigaction(SIGUSR1, &action, nullptr) != 0) {
        return 1;
    }
#endif
    IoThread reader;
    QTimer interruptReader;
    interruptReader.setInterval(20);
    QObject::connect(&interruptReader, &QTimer::timeout, &interruptReader, [&] { reader.interrupt(); });
    const auto fail = [&] {
        if (interruptReader.isActive()) {
            return;
        }
        reader.interrupt();
        interruptReader.start();
        if (hooks.onTransportFailure) {
            hooks.onTransportFailure();
        }
    };
    std::atomic_bool writerFailed = false;
    auto* dispatcher = application.eventDispatcher();
    QObject::connect(dispatcher, &QAbstractEventDispatcher::aboutToBlock, &interruptReader, [&] {
        if (writerFailed.exchange(false)) {
            fail();
        }
    });
    Output output(
        [&] {
            writerFailed.store(true);
            dispatcher->wakeUp();
        },
        hooks);
    const auto publish = [&](QByteArray line) {
        if (!reader.stopped.load() && !output.publish(std::move(line))) {
            fail();
        }
    };
    Session session(workspace, workers, publish, maxBatchQueries, fail, hooks.beforeCompletionPost, mode, [&] {
        return output.availableForTools();
    });
    Framer framer;
    [[maybe_unused]] SearchProfile::Clock::time_point inputArrived;
    const Framer::Receiver receive = [&](QByteArrayView frame) {
        try {
            if (const auto reply = session.handle(frame, inputArrived)) {
                publish(Tools::wireLine(*reply));
            }
        } catch (const std::bad_alloc&) {
            fail();
        }
        return !reader.stopped.load();
    };

    // The blocking input handoff bounds the queue to one chunk. Only the writer waits for stdout.
    if (hooks.beforeReaderStart) {
        hooks.beforeReaderStart();
    }
    reader.start([&] {
        Buffer buffer;
        bool ok = true;
        qsizetype count;
        do {
            count = readInput(buffer, reader);
            if (count < 0) {
                ok = false;
                break;
            }
            const auto received = SearchProfile::Clock::now();
            QMetaObject::invokeMethod(
                &application,
                [&] {
                    inputArrived = received;
                    if (count == 0) {
                        if (hooks.onEof) {
                            hooks.onEof();
                        }
                        session.shutdown();
                        ok = framer.finish(receive);
                    } else {
                        ok = framer.feed({ buffer.data(), count }, receive);
                    }
                },
                Qt::BlockingQueuedConnection);
        } while (ok && count > 0);
        QMetaObject::invokeMethod(
            &application,
            [ok] { QCoreApplication::exit(ok ? 0 : 1); },
            Qt::QueuedConnection);
    });
    const int status = application.exec();
    interruptReader.stop();
    session.shutdown();
    reader.join();
    const bool drained = output.finish();
    if (status || reader.stopped.load() || !drained) {
        std::fputs("MCP stdio operation failed.\n", stderr);
        return 1;
    }
    return 0;
} catch (const std::system_error& error) {
    std::fprintf(stderr, "Cannot start MCP stdio: %s\n", error.what());
    return 1;
}

} // namespace treemcp::StdioServer
