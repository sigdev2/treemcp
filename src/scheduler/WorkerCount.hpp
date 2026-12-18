#ifndef TREEMCP_WORKERCOUNT_HPP
#define TREEMCP_WORKERCOUNT_HPP

#include <QString>

namespace treemcp::WorkerCount {

inline constexpr int MAX_WORKERS = 8;
int recommended();

#ifdef Q_OS_LINUX
int withCpuQuota(int available, const QString& root, const QByteArray& membership);
#endif

} // namespace treemcp::WorkerCount
#endif // TREEMCP_WORKERCOUNT_HPP
