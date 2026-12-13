#ifndef TREEMCP_STDIOSERVER_HPP
#define TREEMCP_STDIOSERVER_HPP

#include "Workspace.hpp"

#include <functional>

class QByteArray;
class QCoreApplication;
class QJsonValue;

namespace treemcp::StdioServer {

// Optional synchronization and fault injection used by the stdio integration tests.
struct Hooks {
    std::function<void(const QJsonValue&)> beforeCompletionPost;
    std::function<void(QByteArray&)> beforeEnqueue;
    std::function<void()> onEof;
    std::function<void()> beforeWrite;
    std::function<void()> onTransportFailure;
    std::function<void()> onWriterWaiting;
    std::function<void()> beforeReaderStart;
};

/** @brief Run the main event loop until stdin closes or a transport operation fails. */
int run(
    QCoreApplication& application,
    const Workspace& workspace,
    int workers,
    int maxBatchQueries,
    const Hooks& hooks = {},
    WorkspaceMode mode = WorkspaceMode::Project);

} // namespace treemcp::StdioServer

#endif // TREEMCP_STDIOSERVER_HPP
