#include "Scheduler.hpp"
#include "SearchProfile.hpp"
#include "WorkerCount.hpp"

#include <QDir>
#include <QFile>
#include <QSemaphore>
#include <QTemporaryDir>

#include <atomic>
#include <chrono>
#include <cstdio>
#include <memory>
#include <stdexcept>
#include <vector>

namespace {

using Clock = std::chrono::steady_clock;

bool checkWorkerCount()
{
    const auto workers = treemcp::WorkerCount::recommended();
    if (workers < 1 || workers > treemcp::WorkerCount::MAX_WORKERS) {
        return false;
    }
#ifdef Q_OS_LINUX
    QTemporaryDir root;
    if (!root.isValid() || !QDir(root.path()).mkpath("parent/child")) {
        return false;
    }
    const auto setQuota = [&](const QString& group, const QByteArray& contents) {
        QFile file(root.path() + group + "/cpu.max");
        return file.open(QIODevice::WriteOnly) && file.write(contents) == contents.size();
    };
    const auto count = [&](int available, const QByteArray& membership = "0::/parent/child\n") {
        return treemcp::WorkerCount::withCpuQuota(available, root.path(), membership);
    };
    return count(6) == 6 && setQuota("", "max 100000\n") && setQuota("/parent", "150000 100000\n") &&
        setQuota("/parent/child", "300000 100000\n") && count(6) == 2 && count(1) == 1 &&
        count(6, "1:cpu:/parent\n") == 6 && count(6, "0::/../parent\n") == 6 &&
        count(6, "0::/\xef\xbb\xbfparent\n") == 6 && setQuota("/parent/child", "10000 100000\n") && count(6) == 1 &&
        setQuota("/parent/child", "10000 0\n") && count(6) == 2 && setQuota("", "100000 100000\n") &&
        count(6, "0::/\n") == 1 && count(6) == 1;
#else
    return true;
#endif
}

bool checkFairness()
{
    QSemaphore started;
    QSemaphore resume;
    QSemaphore finished;
    std::vector<int> order;
    const std::atomic_bool cancelled = false;
    treemcp::Scheduler scheduler(2);
    treemcp::FileJobs files;
    for (int i = 0; i < 2; ++i) {
        scheduler.submit(i, [&] {
            started.release();
            resume.acquire();
        });
    }
    started.acquire(2);
    scheduler.submit(2, [&] { order.push_back(2); });
    scheduler.submit(3, [&] { order.push_back(3); });
    scheduler.submit(4, [&] {
        order.push_back(4);
        finished.release();
    });
    const treemcp::SearchStop stop { cancelled, Clock::time_point::max() };
    scheduler.submitFile(files, stop, [&] { order.push_back(1); });
    scheduler.submitFile(files, stop, [&] { order.push_back(5); });
    const bool removed = scheduler.remove(3);
    resume.release(); // Keep the second worker parked so the dequeue order is observable.
    finished.acquire();
    scheduler.joinFiles(files);
    resume.release();
    scheduler.shutdown();
    return removed && order == std::vector<int> { 1, 2, 5, 4 };
}

bool checkCapacity()
{
    QSemaphore started;
    QSemaphore resume;
    const std::atomic_bool cancelled = false;
    treemcp::Scheduler scheduler(2);
    treemcp::FileJobs files;
    const auto file = [&] {
        started.release();
        resume.acquire();
    };
    for (int i = 0; i < 2; ++i) {
        scheduler.submitFile(files, { cancelled, Clock::time_point::max() }, file);
    }
    started.acquire(2); // One batch can occupy both workers.
    const bool overflow =
        scheduler.submitFile(files, { cancelled, Clock::now() + std::chrono::milliseconds(20) }, [] {});
    std::atomic_bool single = false;
    scheduler.submit(1, [&] { single = true; });
    const bool bounded = !single.load();
    resume.release(2);
    scheduler.joinFiles(files);
    scheduler.shutdown();
    return !overflow && bounded && single.load();
}

bool checkCancelledChildren()
{
    treemcp::Scheduler scheduler(2);
    treemcp::FileJobs files;
    QSemaphore started;
    QSemaphore resumeSingle;
    QSemaphore resumeFile;
    std::atomic_bool cancelled = false;
    const treemcp::SearchStop stop { cancelled, Clock::time_point::max() };
    auto runningState = std::make_shared<int>(1);
    auto queuedState = std::make_shared<int>(2);
    const std::weak_ptr<int> running = runningState;
    const std::weak_ptr<int> queued = queuedState;
    std::atomic_bool queuedRan = false;
    scheduler.submit(1, [&] {
        started.release();
        resumeSingle.acquire();
    });
    scheduler.submitFile(files, stop, [&, state = std::move(runningState)] {
        started.release();
        resumeFile.acquire();
    });
    started.acquire(2);
    scheduler.submitFile(files, stop, [&, state = std::move(queuedState)] { queuedRan = true; });
    cancelled = true;
    scheduler.cancelFiles(files);
    const bool removed = queued.expired() && !running.expired();
    resumeFile.release();
    scheduler.joinFiles(files);
    const bool released = running.expired() && !queuedRan;
    resumeSingle.release();
    scheduler.shutdown();
    if (removed && released) {
        std::puts("Cancelled queued child released immediately; running child's state released before join returned");
    }
    return removed && released;
}

bool checkOwnerIsolation()
{
    treemcp::Scheduler scheduler(2);
    treemcp::FileJobs first;
    treemcp::FileJobs second;
    const std::atomic_bool cancelled = false;
    const treemcp::SearchStop stop { cancelled, Clock::time_point::max() };
    QSemaphore parked;
    QSemaphore releaseSingle;
    QSemaphore releaseFirst;
    QSemaphore releaseSecond;
    QSemaphore secondStarted;
    scheduler.submit(1, [&] {
        parked.release();
        releaseSingle.acquire();
    });
    scheduler.submitFile(first, stop, [&] {
        parked.release();
        releaseFirst.acquire();
    });
    parked.acquire(2);
    scheduler.submitFile(second, stop, [&] {
        secondStarted.release();
        releaseSecond.acquire();
    });
    QSemaphore submitting;
    bool submitted = true;
    std::thread blocked([&] {
        submitting.release();
        submitted = scheduler.submitFile(first, stop, [] {});
    });
    submitting.acquire();
    scheduler.cancelFiles(first);
    blocked.join();
    releaseFirst.release();
    scheduler.joinFiles(first);
    const bool unaffected = secondStarted.tryAcquire(1, 1000);
    releaseSecond.release();
    releaseSingle.release();
    scheduler.joinFiles(second);
    scheduler.shutdown();
    return !submitted && unaffected;
}

bool checkReservation()
{
    treemcp::Scheduler scheduler(2);
    treemcp::FileJobs files;
    const std::atomic_bool cancelled = false;
    const treemcp::SearchStop stop { cancelled, Clock::time_point::max() };
    QSemaphore started;
    QSemaphore resume;
    scheduler.reserveWorkerForSingles(true);
    scheduler.submitFile(files, stop, [&] {
        started.release();
        resume.acquire();
    });
    started.acquire();
    QSemaphore anotherFile;
    QSemaphore single;
    scheduler.submit(1, [&] { single.release(); });
    const treemcp::SearchStop deadline { cancelled, Clock::now() + std::chrono::milliseconds(20) };
    const bool blocked = !scheduler.submitFile(files, deadline, [] {});
    const bool reserved = single.tryAcquire(1, 1000);
    scheduler.reserveWorkerForSingles(false);
    const bool released =
        scheduler.submitFile(files, stop, [&] { anotherFile.release(); }) && anotherFile.tryAcquire(1, 1000);
    resume.release();
    scheduler.joinFiles(files);
    scheduler.shutdown();
    return blocked && reserved && released;
}

bool checkInlineCapacity()
{
    treemcp::Scheduler scheduler(1);
    treemcp::FileJobs files;
    const std::atomic_bool cancelled = false;
    const treemcp::SearchStop stop { cancelled, Clock::time_point::max() };
    QSemaphore started;
    QSemaphore release;
    bool overlapped = false;
    const bool ran = scheduler.tryRunFileInline(files, stop, [&] {
        scheduler.submit(1, [&] {
            started.release();
            release.acquire();
        });
        overlapped = started.tryAcquire(1, 50);
    });
    const bool workerStarted = overlapped || started.tryAcquire(1, 1000);
    const bool ranWhileOccupied = scheduler.tryRunFileInline(files, stop, [] {});
    release.release();
    scheduler.shutdown();
    return ran && workerStarted && !overlapped && !ranWhileOccupied;
}

bool checkExceptions()
{
    treemcp::Scheduler scheduler(1);
    treemcp::FileJobs failed;
    treemcp::FileJobs other;
    treemcp::FileJobs inlined;
    const std::atomic_bool cancelled = false;
    const treemcp::SearchStop stop { cancelled, Clock::time_point::max() };
    QSemaphore started;
    QSemaphore release;
    QSemaphore next;
    scheduler.submit(1, [] { throw std::bad_alloc(); });
    auto resource = std::make_shared<int>(1);
    std::weak_ptr<int> capture = resource;
#ifdef TREEMCP_SEARCH_PROFILE
    QTemporaryDir directory;
    if (!directory.isValid() || !qputenv("TREEMCP_SEARCH_PROFILE_DIR", directory.path().toUtf8())) {
        return false;
    }
    const treemcp::SearchProfile::Request profile(1, QStringLiteral("check"));
#endif
    scheduler.submitFile(failed, stop, [&, owned = std::move(resource)] {
        static_cast<void>(owned);
        started.release();
        release.acquire();
        throw std::runtime_error("file failed");
    });
    const bool entered = started.tryAcquire(1, 1000);
    bool submitted = false;
    std::jthread submitter([&] { submitted = scheduler.submitFile(other, stop, [&] { next.release(); }); });
    release.release();
    scheduler.joinFiles(failed);
    submitter.join();
    scheduler.joinFiles(other);
    const auto caught = [&](const treemcp::FileJobs& owner) {
        try {
            scheduler.rethrowFileError(owner);
        } catch (const std::runtime_error& error) {
            return QByteArray(error.what()) == "file failed";
        }
        return false;
    };
    if (!entered || !submitted || !next.tryAcquire() || !capture.expired() || !failed.stopSignal() || !caught(failed)) {
        return false;
    }
    try {
        scheduler.tryRunFileInline(inlined, stop, [] { throw std::runtime_error("file failed"); });
        return false;
    } catch (const std::runtime_error&) {
        scheduler.joinFiles(inlined);
    }
    scheduler.submit(2, [&] {
        treemcp::SearchProfile::count(treemcp::SearchProfile::Phase::Query);
        next.release();
    });
    if (!next.tryAcquire(1, 1000) || !caught(inlined)) {
        return false;
    }
#ifdef TREEMCP_SEARCH_PROFILE
    return profile.phases[static_cast<size_t>(treemcp::SearchProfile::Phase::Query)].calls == 0;
#else
    return true;
#endif
}

} // namespace

int main()
{
    return checkWorkerCount() && checkFairness() && checkCapacity() && checkCancelledChildren() &&
            checkOwnerIsolation() && checkReservation() && checkInlineCapacity() && checkExceptions()
        ? 0
        : 1;
}
