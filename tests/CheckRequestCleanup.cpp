#include "Scheduler.hpp"
#include "Tools.hpp"
#include "Workspace.hpp"

#include <QDebug>
#include <QFile>
#include <QJsonArray>
#include <QTemporaryDir>

#include <array>
#include <set>

extern "C" int __sanitizer_install_malloc_and_free_hooks(
    void (*allocated)(const volatile void*, size_t),
    void (*released)(const volatile void*));

namespace {

// Record across workers without allocating inside allocator callbacks. Replay after the call.
struct Event {
    const volatile void* pointer;
    bool allocated;
};
std::array<Event, 65536> events;
size_t count = 0;
std::mutex mutex;
bool recording = false;

void record(const volatile void* pointer, bool allocated)
{
    std::lock_guard lock(mutex);
    if (recording) {
        if (count < events.size()) {
            events[count] = { pointer, allocated };
        }
        ++count;
    }
}

} // namespace

int main()
{
    QTemporaryDir directory;
    QFile file(directory.filePath("source.py"));
    const treemcp::Workspace workspace { treemcp::WorkspaceNode::openRoot(directory.path()), {} };
    const treemcp::Tools::Catalog catalog;
    treemcp::Scheduler scheduler(1);
    const std::atomic_bool cancelled = false;
    using Clock = std::chrono::steady_clock;
    if (!__sanitizer_install_malloc_and_free_hooks(
            [](const volatile void* p, size_t) { record(p, true); },
            [](const volatile void* p) { record(p, false); }))
    {
        return 1;
    }
    for (const auto& name : { QStringLiteral("structural_search"),
                              QStringLiteral("batch_search"),
                              QStringLiteral("definitions"),
                              QStringLiteral("references"),
                              QStringLiteral("repository_map"),
                              QStringLiteral("dependencies"),
                              QStringLiteral("metrics"),
                              QStringLiteral("query_validate"),
                              QStringLiteral("node_at"),
                              QStringLiteral("outline"),
                              QStringLiteral("source"),
                              QStringLiteral("tests"),
                              QStringLiteral("callers"),
                              QStringLiteral("callees") })
    {
        const bool repository = name == "repository_map" || name == "dependencies";
        const bool graph = name == "tests" || name == "callers" || name == "callees";
        // Warm Qt resource and thread-local initialization before observing the next request.
        for (const bool measure : { false, true }) {
            const QByteArray identifier = measure ? "expected" : "warmup";
            const QByteArray source = repository ? "import " + identifier + "\ndef main(): pass"
                : (name == "outline" || name == "source" || name == "references" || graph ||
                                       name == "definitions" || name == "metrics")
                ? "def " + identifier + "(): " + identifier + "()\ndef test_run(): " + identifier + "()"
                : identifier;
            if (!file.open(QIODevice::WriteOnly) || file.write(source) != source.size()) {
                return 1;
            }
            file.close();
            QJsonObject query { { "language", "python" },
                                { "query", measure ? "(identifier) @name" : "(identifier) @warmup" } };
            QJsonObject args;
            if (name == "batch_search") {
                query.insert("id", "names");
                args.insert("queries", QJsonArray { query });
            } else {
                args = query;
            }
            const bool planned = repository || graph || name == "outline" || name == "definitions" || name == "node_at" ||
                name == "metrics" || name == "source" || name == "references";
            if (planned) {
                args = { { "operation", name }, { "file", "source.py" }, { "projectRoot", directory.path() } };
                if (repository) {
                    args.insert("scope", ".");
                    if (name == "repository_map") {
                        args.remove("file");
                    }
                } else if (name == "references") {
                    args.insert("name", QString::fromLatin1(identifier));
                } else if (name == "outline") {
                    args.insert("documentation", true);
                } else if (name == "source") {
                    args.insert("target", QString::fromLatin1(identifier));
                } else if (name == "metrics") {
                    args.insert("breakdown", true);
                } else if (name == "node_at") {
                    args.insert("language", "python");
                    args.insert("startByte", 0);
                    args.insert("maxTextBytes", 32);
                } else if (name == "definitions") {
                    args.insert("details", true);
                    args.insert("kinds", QJsonArray { "class", "function", "variable" });
                } else if (graph) {
                    args.insert("scope", ".");
                    args.insert("target", QString::fromLatin1(identifier));
                    if (name == "callers") {
                        args.insert("impact", true);
                    }
                }
            } else if (name == "query_validate") {
                args.insert("explain", true);
                args.insert("query", QString::fromLatin1("(identifier) @" + identifier));
            } else {
                args.insert("paths", QJsonArray { "." });
            }
            const QJsonObject params { { "name", planned ? QStringLiteral("symbol_search") : name },
                                       { "arguments", args } };
            {
                std::lock_guard lock(mutex);
                count = 0;
                recording = measure;
            }
            size_t withReply = 0;
            {
                auto reply = catalog.call(1, params, [&](const QString& tool, const QJsonObject& admitted) {
                    treemcp::FileJobs files;
                    return treemcp::Tools::execute(
                        1,
                        tool,
                        admitted,
                        workspace,
                        { cancelled, Clock::now() + std::chrono::seconds(10) },
                        scheduler,
                        &files);
                });
                if (!reply) {
                    return 1;
                }
                auto data = reply->value("result").toObject().value("structuredContent").toObject();
                if (name == "batch_search") {
                    data = data.value("items").toArray().at(0).toObject();
                }
                if (planned) {
                    data = data.value("evidence").toObject();
                }
                QJsonValue actual;
                if (name == "repository_map") {
                    actual = data.value("inventory").toObject().value("entryPoints").toArray().at(0).toObject().value("qualifiedName");
                } else if (name == "dependencies") {
                    actual = data.value("imports").toArray().at(0).toObject().value("spelling");
                } else if (graph) {
                    actual = data.value("edges").toArray().at(0).toObject().value("spelling");
                } else if (name == "source") {
                    actual = data.value("source").toObject().value("qualifiedName");
                } else if (name == "references") {
                    actual = data.value("references").toArray().at(0).toObject().value("name");
                } else if (name == "definitions") {
                    const auto items = data.value("items").toArray();
                    actual = items.at(1).toObject().value("matches").toArray().at(0).toObject().value("name");
                } else if (name == "node_at") {
                    actual = data.value("node").toObject().value("text");
                } else if (name == "metrics") {
                    actual = data.value("functions").toArray().at(0).toObject().value("qualifiedName");
                } else if (name == "query_validate") {
                    const auto patterns = data.value("explanation").toObject().value("patterns").toArray();
                    actual = patterns.at(0).toObject().value("captures").toArray().at(0).toObject().value("name");
                } else if (name == "outline") {
                    actual = data.value("entries").toArray().at(0).toObject().value("name");
                } else {
                    const auto match = data.value("matches").toArray().at(0).toObject();
                    actual = match.value("captures").toArray().at(0).toObject().value("text");
                }
                if (actual.toString() != (name == "repository_map" ? QStringLiteral("main") : QString::fromLatin1(identifier))) {
                    return 1;
                }
                std::lock_guard lock(mutex);
                withReply = count;
            }
            {
                std::lock_guard lock(mutex);
                recording = false;
            }
            if (measure) {
                if (count > events.size() || withReply == 0 || withReply == count) {
                    return 1;
                }
                std::set<const volatile void*> live;
                for (size_t i = 0; i < count; ++i) {
                    if (events[i].allocated) {
                        live.insert(events[i].pointer);
                    } else {
                        live.erase(events[i].pointer);
                    }
                }
                qInfo() << name << count << "allocation/free events," << live.size()
                        << "request allocations still live after releasing reply";
                if (!live.empty()) {
                    return 1;
                }
            }
        }
    }
    return 0;
}
