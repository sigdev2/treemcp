#include "Session.hpp"
#include "Workspace.hpp"

#include <cstdio>
#include <QCoreApplication>
#include <QEvent>
#include <QEventLoop>
#include <QFile>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QTemporaryDir>

namespace {

// The worker has already stored the reply when it posts the completion event.
class BeforePublication : public QObject {
public:
    BeforePublication(treemcp::Session& target, QEventLoop& events) :
            session(target),
            loop(events)
    {
    }
    int id = 0;
    int completions = 0;

protected:
    bool eventFilter(QObject*, QEvent* event) override
    {
        if (event->type() == QEvent::MetaCall) {
            ++completions;
            if (id) {
                session.handle(
                    R"({"jsonrpc":"2.0","method":"notifications/cancelled","params":{"requestId":)" +
                    QByteArray::number(id) + "}}");
            }
            loop.quit();
        }
        return false;
    }

private:
    treemcp::Session& session;
    QEventLoop& loop;
};

bool checkSynchronousWorkspace(const QString& projectRoot)
{
    const treemcp::Workspace shared { QFileInfo(projectRoot).absolutePath(), {} };
    treemcp::Session
        session(shared, 1, {}, treemcp::Tools::DEFAULT_BATCH_QUERIES, {}, {}, treemcp::WorkspaceMode::MultiProject);
    if (!session.handle(
            R"({"jsonrpc":"2.0","id":1,"method":"initialize","params":{"capabilities":{},"protocolVersion":"2025-11-25","clientInfo":{"name":"test","version":"1"}}})"))
    {
        return false;
    }
    session.handle(R"({"jsonrpc":"2.0","method":"notifications/initialized"})");
    const auto call = [&](int id, const QString& name, const QJsonObject& arguments) {
        const QJsonObject request { { "jsonrpc", "2.0" },
                                    { "id", id },
                                    { "method", "tools/call" },
                                    { "params", QJsonObject { { "name", name }, { "arguments", arguments } } } };
        return session.handle(QJsonDocument(request).toJson(QJsonDocument::Compact))
            .value_or(QJsonObject {})
            .value("result")
            .toObject()
            .value("structuredContent")
            .toObject();
    };
    const auto check = call(2, QStringLiteral("check_workspace"), QJsonObject { { "projectRoot", projectRoot } });
    const auto workspaceId = check.value("workspaceId").toString();
    if (check.value("matches") != true || workspaceId.isEmpty()) {
        return false;
    }
    const auto search = call(
        3,
        QStringLiteral("structural_search"),
        QJsonObject { { "workspaceId", workspaceId },
                      { "path", "source.py" },
                      { "language", "python" },
                      { "query", "(identifier) @name" } });
    const auto match = search.value("matches").toArray().at(0).toObject();
    return match.value("path") == "source.py" &&
        match.value("captures").toArray().at(0).toObject().value("text") == "expected";
}

} // namespace

int main(int argc, char** argv)
{
    QCoreApplication app(argc, argv);
    QTemporaryDir directory;
    QFile file(directory.filePath("source.py"));
    if (!file.open(QIODevice::WriteOnly) || file.write("expected") != 8) {
        return 1;
    }
    file.close();
    if (!checkSynchronousWorkspace(directory.path())) {
        std::fputs("Synchronous session did not read from the selected project\n", stderr);
        return 1;
    }
    const treemcp::Workspace workspace { treemcp::WorkspaceNode::openRoot(directory.path()), {} };
    QList<QJsonObject> replies;
    treemcp::Session session(workspace, 2, [&](const QByteArray& line) {
        replies.append(QJsonDocument::fromJson(line).object());
    });
    if (!session.handle(
            R"({"jsonrpc":"2.0","id":1,"method":"initialize","params":{"capabilities":{},"protocolVersion":"2025-11-25","clientInfo":{"name":"test","version":"1"}}})"))
    {
        return 1;
    }
    session.handle(R"({"jsonrpc":"2.0","method":"notifications/initialized"})");
    const auto delayed = session.handle(
        R"({"jsonrpc":"2.0","id":"delayed","method":"tools/call","params":{"name":"syntax_tree","arguments":{"language":"python","source":"x","deadlineMs":1000}}})",
        std::chrono::steady_clock::now() - std::chrono::seconds(2));
    if (!delayed ||
        delayed->value("result").toObject().value("content").toArray().first().toObject().value("text") !=
            "Request deadline exceeded")
    {
        return 1;
    }
    QEventLoop loop;
    BeforePublication gate(session, loop);
    session.installEventFilter(&gate);
    const QByteArray single =
        R"({"name":"structural_search","arguments":{"paths":["."],"language":"python","query":"(identifier) @name"}})";
    const QByteArray batch =
        R"({"name":"batch_search","arguments":{"paths":["."],"queries":[{"id":"names","language":"python","query":"(identifier) @name"}]}})";
    const auto call = [&](int id, const QByteArray& params) {
        return session.handle(R"({"jsonrpc":"2.0","method":"tools/call","id":)" + QByteArray::number(id) +
                              R"(,"params":)" + params + '}');
    };
    int id = 1;
    for (const auto& params : { single, batch }) {
        for (const bool cancel : { true, false }) {
            ++id;
            gate.id = cancel ? id : 0;
            if (call(id, params)) {
                return 1;
            }
            loop.exec();
            if (gate.completions != id - 1 || replies.size() != (cancel ? 0 : 1)) {
                return 1;
            }
            if (!cancel) {
                const auto reply = replies.takeFirst();
                auto result = reply.value("result").toObject().value("structuredContent").toObject();
                if (params == batch) {
                    result = result.value("items").toArray().at(0).toObject();
                }
                const auto match = result.value("matches").toArray().at(0).toObject();
                const auto capture = match.value("captures").toArray().at(0).toObject();
                if (reply.value("id") != id || capture.value("text") != "expected") {
                    return 1;
                }
            }
        }
    }
    const int cancelled = ++id;
    gate.id = cancelled;
    // Until the first completion event runs, its coordinator slot remains reserved.
    if (call(cancelled, single) || call(++id, single) || call(++id, batch)) {
        return 1;
    }
    while (gate.completions < id - 1) {
        loop.exec();
    }
    QSet<int> delivered;
    for (const auto& reply : replies) {
        const auto data = reply.value("result").toObject().value("structuredContent").toObject();
        if (data.isEmpty() || data.value("incomplete") != false) {
            return 1;
        }
        delivered.insert(reply.value("id").toInt());
    }
    if (delivered != QSet<int> { cancelled + 1, cancelled + 2 } || replies.size() != 2) {
        return 1;
    }
    std::puts("Cancelled results before publication and delivered replies from the two other searches");
    return 0;
}
