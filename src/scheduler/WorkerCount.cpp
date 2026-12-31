#include "WorkerCount.hpp"

#include <QThread>

#include <algorithm>

#ifdef Q_OS_WIN
#include <bit>
#include <qt_windows.h>
#elif defined(Q_OS_LINUX)
#include <QFile>
#endif

namespace treemcp::WorkerCount {

#ifdef Q_OS_LINUX
namespace {

QByteArray readLimit(const QString& path, qint64 limit)
{
    QFile file(path);
    if (!file.open(QIODevice::ReadOnly)) {
        return {};
    }
    const auto bytes = file.read(limit + 1);
    return bytes.size() > limit ? QByteArray {} : bytes;
}

int applyQuota(int available, const QString& directory)
{
    const auto fields = readLimit(directory + "/cpu.max", 128).simplified().split(' ');
    if (fields.size() != 2 || fields.first() == "max") {
        return available;
    }
    const auto quota = fields.first().toLongLong();
    const auto period = fields.last().toLongLong();
    if (quota <= 0 || period <= 0) {
        return available;
    }
    // A fractional CPU can still run a worker for part of each period.
    return static_cast<int>(std::min<qint64>(available, 1 + (quota - 1) / period));
}

} // namespace

int withCpuQuota(int available, const QString& root, const QByteArray& membership)
{
    // A cgroup v2 parent can impose a tighter limit than the current group.
    for (const auto& line : membership.split('\n')) {
        if (!line.startsWith("0::/")) {
            continue;
        }
        auto directory = root;
        available = applyQuota(available, directory);
        const auto path = line.sliced(4);
        if (!path.isValidUtf8() || path.contains('\0') || path.size() > 4096 || path.count('/') >= 64) {
            break;
        }
        for (const auto& part : path.split('/')) {
            if (part.isEmpty() || part == "." || part == ".." || available == 1) {
                break;
            }
            // Preserve an initial U+FEFF in a component as part of its name.
            directory += QString::fromUtf8('/' + part);
            available = applyQuota(available, directory);
        }
        break;
    }
    return available;
}
#endif

int recommended()
{
    int available = QThread::idealThreadCount();
#ifdef Q_OS_WIN
    DWORD_PTR processMask = 0;
    DWORD_PTR systemMask = 0;
    if (GetProcessAffinityMask(GetCurrentProcess(), &processMask, &systemMask) && processMask != 0) {
        available = std::popcount(processMask);
    }
#elif defined(Q_OS_LINUX)
    // Qt accounts for CPU affinity, but a time quota can restrict it further.
    if (available > 1) {
        available = withCpuQuota(
            available,
            QStringLiteral("/sys/fs/cgroup"),
            readLimit(QStringLiteral("/proc/self/cgroup"), 16384));
    }
#endif
    return std::clamp(available, 1, MAX_WORKERS);
}

} // namespace treemcp::WorkerCount
