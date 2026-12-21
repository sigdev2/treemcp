#include "BatchSearch.hpp"
#include "Scheduler.hpp"
#include "Tools.hpp"
#include "Workspace.hpp"

#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QSemaphore>
#include <QTemporaryDir>
#include <cerrno>
#include <cstdio>
#include <dirent.h>
#include <future>
#include <stdexcept>
#include <tree_sitter/api.h>
#include <unistd.h>

namespace {

std::atomic_int reads = 0;
std::atomic_int builds = 0;
std::atomic_int liveTrees = 0;
std::atomic_bool ownershipError = false;
// A shared header may be parsed once per requested grammar from one live buffer.
thread_local int parsesOnNextRead = 1;
thread_local int pendingParses = 0;
thread_local const TSTree* ownedTree = nullptr;
using Clock = std::chrono::steady_clock;
constexpr auto SEARCH_DEADLINE = Clock::time_point {} + std::chrono::seconds(1);
constexpr auto BEFORE = SEARCH_DEADLINE - std::chrono::microseconds(1);
constexpr auto AFTER = SEARCH_DEADLINE + std::chrono::microseconds(1);
static_assert(treemcp::batchOutputDeadline(SEARCH_DEADLINE, BEFORE) == BEFORE + std::chrono::milliseconds(5));
static_assert(treemcp::batchOutputDeadline(SEARCH_DEADLINE, AFTER) == AFTER + std::chrono::milliseconds(5));
static_assert(treemcp::batchOutputDeadline(SEARCH_DEADLINE, Clock::time_point {}) == SEARCH_DEADLINE);
Clock::time_point delayCleanupUntil {};
bool failParse = false;
std::atomic_bool* cancelOnTreeRelease = nullptr;
enum class Failure { None, Scanner, Worker };
Failure injectFailure = Failure::None;
thread_local int syntheticEntry = -1;
thread_local char firstByte = 0;
QSemaphore firstParked;
QSemaphore firstRelease;

} // namespace

extern "C" ssize_t __real_read(int fd, void* buffer, size_t size);
extern "C" ssize_t __wrap_read(int fd, void* buffer, size_t size);
extern "C" TSTree* __real_ts_parser_parse_with_options(TSParser*, const TSTree*, TSInput, TSParseOptions);
extern "C" TSTree* __wrap_ts_parser_parse_with_options(TSParser*, const TSTree*, TSInput, TSParseOptions);
extern "C" void __real_ts_tree_delete(TSTree* tree);
extern "C" void __wrap_ts_tree_delete(TSTree* tree);
extern "C" dirent* __real_readdir(DIR* directory);
extern "C" dirent* __wrap_readdir(DIR* directory);

extern "C" dirent* __wrap_readdir(DIR* directory)
{
    if (syntheticEntry < 0) {
        return __real_readdir(directory);
    }
    static thread_local dirent entry {};
    if (syntheticEntry == 1 && injectFailure == Failure::Scanner) {
        if (!firstParked.tryAcquire(1, 3000)) {
            throw std::runtime_error("test scanner did not observe the first read");
        }
        throw std::runtime_error("test scan failure");
    }
    if (syntheticEntry == 2) {
        errno = 0;
        return nullptr;
    }
    entry.d_type = DT_REG;
    std::snprintf(entry.d_name, sizeof(entry.d_name), "%c.py", 'a' + syntheticEntry++);
    return &entry;
}

extern "C" ssize_t __wrap_read(int fd, void* buffer, size_t size)
{
    const bool start = lseek(fd, 0, SEEK_CUR) == 0;
    if (start) {
        if (pendingParses || ownedTree) {
            ownershipError = true;
        }
        pendingParses = parsesOnNextRead;
        parsesOnNextRead = 1;
        ++reads;
    }
    const auto bytes = __real_read(fd, buffer, size);
    if (start && bytes > 0) {
        firstByte = *static_cast<const char*>(buffer);
    }
    return bytes;
}

extern "C" TSTree*
    __wrap_ts_parser_parse_with_options(TSParser* parser, const TSTree* previous, TSInput input, TSParseOptions options)
{
    if (pendingParses <= 0 || ownedTree) {
        ownershipError = true;
    }
    --pendingParses;
    ++builds;
    if (injectFailure != Failure::None && firstByte == 'a') {
        firstParked.release();
        firstRelease.acquire();
    } else if (injectFailure == Failure::Worker && firstByte == 'b') {
        if (!firstParked.tryAcquire(1, 3000)) {
            throw std::runtime_error("test worker did not observe the first read");
        }
        throw std::runtime_error("test file failure");
    }
    if (failParse) {
        return nullptr;
    }
    TSTree* tree = __real_ts_parser_parse_with_options(parser, previous, input, options);
    if (tree) {
        ownedTree = tree;
        ++liveTrees;
    }
    return tree;
}

extern "C" void __wrap_ts_tree_delete(TSTree* tree)
{
    if (tree) {
        if (tree != ownedTree) {
            ownershipError = true;
        }
        if (delayCleanupUntil != Clock::time_point {}) {
            std::this_thread::sleep_until(delayCleanupUntil);
        }
        if (cancelOnTreeRelease) {
            cancelOnTreeRelease->store(true);
        }
        ownedTree = nullptr;
        --liveTrees;
    }
    __real_ts_tree_delete(tree);
}

int main()
{
    QTemporaryDir directory;
    for (const auto& name : { "a.py", "b.py", "c.cpp" }) {
        QFile file(directory.filePath(QString::fromLatin1(name)));
        if (!file.open(QIODevice::WriteOnly) || file.write(name, 1) != 1) {
            return 1;
        }
    }
    const treemcp::Workspace workspace { treemcp::WorkspaceNode::openRoot(directory.path()), {} };
    QJsonArray queries;
    for (int i = 0; i < 16; ++i) {
        queries.append(QJsonObject { { "id", QString::number(i) },
                                     { "language", i % 2 ? "cpp" : "python" },
                                     { "query", "(identifier) @name" } });
    }
    QJsonObject args { { "paths", QJsonArray { ".", "a.py", "." } }, { "queries", queries } };
    std::atomic_bool cancelled = false;
    const treemcp::Tools::Catalog catalog;
    treemcp::Scheduler scheduler(4);
    auto deadline = Clock::now() + std::chrono::seconds(30);
    const auto call = [&](const QString& tool = QStringLiteral("batch_search")) {
        return catalog
            .call(
                1,
                { { "name", tool }, { "arguments", args } },
                [&](const QString& name, const QJsonObject& admitted) {
                    treemcp::FileJobs files;
                    return treemcp::Tools::execute(
                        1,
                        name,
                        admitted,
                        workspace,
                        { cancelled, deadline },
                        scheduler,
                        &files);
                })
            ->value("result")
            .toObject();
    };
    for (int i = 1; i <= 2; ++i) {
        const auto data = call().value("structuredContent").toObject();
        if (!data.contains("stats") || data.value("incomplete").toBool() || reads != i * 3 || builds != i * 3 ||
            liveTrees != 0 || ownershipError.load())
        {
            return 1;
        }
        if (i == 1) {
            // Expiry between worker completion and publication must preserve all retained results.
            auto expected = data;
            auto items = expected.value("items").toArray();
            for (qsizetype index = 0; index < items.size(); ++index) {
                auto item = items.at(index).toObject();
                item.insert("incomplete", true);
                items[index] = item;
            }
            expected.insert("items", items);
            expected.insert("incomplete", true);
            expected.insert("deadlineExceeded", true);
            const auto late = treemcp::Tools::deadlineReply(1, treemcp::Tools::dataReply(1, data));
            const auto result = late.value("result").toObject();
            const auto text = result.value("content").toArray().first().toObject().value("text").toString();
            if (late.value("id") != 1 || result.value("structuredContent") != expected ||
                QJsonDocument::fromJson(text.toUtf8()).object() != expected)
            {
                return 1;
            }
        }
    }
    args.insert("paths", QJsonArray { ".", "../invalid" });
    if (!call().value("isError").toBool()) {
        return 1;
    }
    args.insert("paths", QJsonArray { "." });
    args.insert("queries", QJsonArray { queries.first(), queries.first() });
    if (!call().value("isError").toBool() || reads != 6 || builds != 6 || liveTrees != 0 || ownershipError.load()) {
        return 1;
    }
    args.insert("paths", QJsonArray { "a.py" });
    args.insert("queries", QJsonArray { queries.first(), queries.at(1) });
    failParse = true;
    const auto failed = call().value("structuredContent").toObject();
    failParse = false;
    const auto affected = failed.value("items").toArray();
    const QJsonArray diagnostic { QJsonObject { { "path", "a.py" }, { "message", "Cannot parse source" } } };
    if (affected.size() != 2 || failed.value("incomplete") != true || failed.value("diagnostics") != diagnostic ||
        affected.first().toObject().value("incomplete") != true ||
        affected.last().toObject().value("incomplete") != false ||
        failed.value("stats").toObject().value("treeBuilds") != 0 || liveTrees != 0)
    {
        return 1;
    }
    // Make the last worker cross the deadline after it has already retained a match.
    args.insert("queries", QJsonArray { queries.first() });
    deadline = Clock::now() + std::chrono::milliseconds(500);
    delayCleanupUntil = deadline;
    const auto partial = call().value("structuredContent").toObject();
    const auto items = partial.value("items").toArray();
    if (items.size() != 1 || items.first().toObject().value("matches").toArray().size() != 1 ||
        !partial.value("incomplete").toBool() || !partial.value("deadlineExceeded").toBool() || liveTrees != 0 ||
        ownershipError.load())
    {
        return 1;
    }
    delayCleanupUntil = {};
    deadline = Clock::now() + std::chrono::seconds(10);
    cancelOnTreeRelease = &cancelled;
    args.insert("paths", QJsonArray { "." });
    const auto stopped = call();
    if (!cancelled || !stopped.isEmpty() || liveTrees != 0 || ownershipError) {
        return 1;
    }
    qInfo("Cancellation during batch child cleanup released every live tree before return");
    cancelled = false;
    cancelOnTreeRelease = nullptr;
    // Fill every admission slot with jobs belonging to a different request.
    treemcp::FileJobs occupied;
    QSemaphore releaseSlots;
    for (size_t i = 0; i < scheduler.workerCount(); ++i) {
        scheduler.submitFile(occupied, { cancelled, Clock::time_point::max() }, [&] { releaseSlots.acquire(); });
    }
    deadline = Clock::now() + std::chrono::milliseconds(500);
    const auto blocked = call().value("structuredContent").toObject();
    releaseSlots.release(static_cast<int>(scheduler.workerCount()));
    scheduler.joinFiles(occupied);
    const auto stats = blocked.value("stats").toObject();
    if (blocked.value("deadlineExceeded") != true || stats.value("filesVisited") != 0 || stats.value("filesRead") != 0)
    {
        return 1;
    }
    // Force the first file onto the queue even with a single worker. The
    // scanner failure must overlap a worker blocked inside the parser.
    QFile queued(directory.filePath("a.py"));
    if (!queued.open(QIODevice::Append) || queued.write(QByteArray(2048, ' ')) != 2048) {
        return 1;
    }
    queued.close();
    for (const auto failure : { Failure::Scanner, Failure::Worker }) {
        treemcp::Scheduler pool(failure == Failure::Scanner ? 1 : 2);
        treemcp::FileJobs files;
        injectFailure = failure;
        auto operation = std::async(std::launch::async, [&] {
            syntheticEntry = 0;
            return catalog.call(1, {{ "name", "batch_search" }, { "arguments", args }},
                [&](const QString& name, const QJsonObject& admitted) {
                    return treemcp::Tools::execute(1, name, admitted, workspace,
                        { cancelled, Clock::time_point::max() }, pool, &files);
                });
        });
        const auto until = Clock::now() + std::chrono::seconds(2);
        while (!files.stopSignal() && Clock::now() < until) {
            std::this_thread::yield();
        }
        const bool joining = files.stopSignal() &&
            operation.wait_for(std::chrono::seconds::zero()) != std::future_status::ready;
        firstRelease.release();
        bool caught = false;
        try {
            operation.get();
        } catch (const std::runtime_error& error) {
            caught = QByteArray(error.what()) == (failure == Failure::Scanner ? "test scan failure" : "test file failure");
        }
        injectFailure = Failure::None;
        if (!joining || !caught || liveTrees != 0 || ownershipError) {
            return 1;
        }
        treemcp::FileJobs other;
        bool ran = false;
        pool.submitFile(other, { cancelled, Clock::time_point::max() }, [&] { ran = true; });
        pool.joinFiles(other);
        if (!ran) {
            return 1;
        }
    }
    // Count actual reads and tree lifetimes, independent of the reported counters.
    for (const auto& name : { "a.py", "b.py" }) {
        QFile file(directory.filePath(QString::fromLatin1(name)));
        const QByteArray source = *name == 'a' ? "def leaf(): pass" : "from a import leaf\ndef run(): leaf()";
        if (!file.open(QIODevice::WriteOnly) || file.write(source) != source.size()) {
            return 1;
        }
    }
    deadline = Clock::now() + std::chrono::seconds(10);
    reads = builds = 0;
    const QJsonArray scope { ".", "a.py" };
    QFile header(directory.filePath("api.h"));
    if (!header.open(QIODevice::WriteOnly) || header.write("void run(void){}") != 16) {
        return 1;
    }
    header.close();
    args = { { "operation", "definitions" }, { "file", "api.h" }, { "language", "c" },
             { "kinds", "method" }, { "projectRoot", directory.path() } };
    const auto search = [&] { return call("symbol_search").value("structuredContent").toObject(); };
    if (search().value("status") != "unsupported" || reads != 0 || builds != 0) {
        return 1;
    }
    args.remove("file");
    args.insert("scope", scope);
    args.insert("language", "python");
    args.insert("kinds", QJsonArray { "class", "function", "method", "type", "variable", "import" });
    args.insert("details", true);
    args.insert("dryRun", true);
    const auto preview = search();
    if (preview.value("status") != "planned" || reads != 0 || builds != 0) {
        return 1;
    }
    args.remove("dryRun");
    const auto names = search();
    if (names.value("plan") != preview.value("plan") || names.value("status") != "complete" ||
        names.value("evidence").toObject().value("items").toArray().size() != 6 || reads != 2 || builds != 2 ||
        liveTrees != 0 || ownershipError)
    {
        return 1;
    }
    args.remove("kinds");
    args.insert("operation", "metrics");
    args.insert("breakdown", true);
    const auto metrics = search();
    if (metrics.value("status") != "complete" || reads != 4 || builds != 4 || liveTrees != 0 || ownershipError) {
        return 1;
    }
    args.remove("details");
    args.remove("breakdown");
    args.insert("operation", "references");
    if (search().value("status") != "invalid" || reads != 4 || builds != 4) {
        return 1;
    }
    args.insert("name", "leaf");
    const auto refs = search();
    if (refs.value("status") != "complete" ||
        refs.value("evidence").toObject().value("references").toArray().size() != 3 || reads != 6 || builds != 6 ||
        liveTrees != 0 || ownershipError)
    {
        return 1;
    }
    args = { { "operation", "repository_map" }, { "projectRoot", directory.path() }, { "scope", scope } };
    reads = builds = 0;
    if (search().value("scanned").toObject().value("treeBuilds") != 4 || reads != 4 || builds != 4 ||
        liveTrees != 0 || ownershipError)
    {
        return 1;
    }
    args.insert("operation", "dependencies");
    if (search().value("status") != "invalid" || reads != 4 || builds != 4) {
        return 1;
    }
    args.insert("file", "a.py");
    args.insert("language", "python");
    if (search().value("scanned").toObject().value("treeBuilds") != 2 || reads != 6 || builds != 6 ||
        liveTrees != 0 || ownershipError)
    {
        return 1;
    }
    QJsonArray group {
        QJsonObject { { "id", "a" }, { "file", "api.h" }, { "language", "c" } },
        QJsonObject { { "id", "b" }, { "file", "a.py" } },
        QJsonObject { { "id", "c" }, { "file", "api.h" }, { "language", "cpp" } },
        QJsonObject { { "id", "d" }, { "file", "a.py" } }
    };
    reads = builds = 0;
    args = { { "operation", "outline" }, { "projectRoot", directory.path() }, { "items", group }, { "dryRun", true } };
    if (search().value("status") != "planned" || reads || builds) {
        return 1;
    }
    args.remove("dryRun");
    group.append(group.first());
    args.insert("items", group);
    if (search().value("status") != "invalid" || reads || builds) {
        return 1;
    }
    group.removeLast();
    parsesOnNextRead = 2;
    args.insert("items", group);
    if (search().value("status") != "complete" || reads != 2 || builds != 3 || pendingParses || liveTrees || ownershipError) {
        return 1;
    }
    cancelOnTreeRelease = &cancelled;
    if (!call("symbol_search").isEmpty() || !cancelled || reads != 3 || builds != 4 || liveTrees || ownershipError) {
        return 1;
    }
    cancelled = false;
    cancelOnTreeRelease = nullptr;
    reads = builds = 0;
    args.insert("operation", "source");
    for (qsizetype i = 0; i < group.size(); ++i) {
        auto item = group.at(i).toObject();
        item.insert("target", item.value("file") == "api.h" ? "run" : "leaf");
        group[i] = item;
    }
    auto invalid = group;
    invalid.append(QJsonObject { { "id", "late" }, { "file", "b.py" } });
    args.insert("items", invalid);
    if (search().value("status") != "invalid" || reads || builds) {
        return 1;
    }
    args.insert("items", group);
    args.insert("dryRun", true);
    if (search().value("status") != "planned" || reads || builds) {
        return 1;
    }
    args.remove("dryRun");
    parsesOnNextRead = 2;
    if (search().value("status") != "complete" || reads != 2 || builds != 3 || pendingParses || liveTrees || ownershipError) {
        return 1;
    }
    cancelOnTreeRelease = &cancelled;
    if (!call("symbol_search").isEmpty() || !cancelled || reads != 3 || builds != 4 || liveTrees || ownershipError) {
        return 1;
    }
    cancelled = false;
    cancelOnTreeRelease = nullptr;
    // The root also occurs in both selectors. No tree can survive a request.
    args = { { "operation", "callers" }, { "file", "a.py" }, { "scope", scope },
             { "target", "leaf" }, { "projectRoot", directory.path() } };
    reads = builds = 0;
    const auto graph = search();
    if (graph.value("evidence").toObject().value("edges").toArray().size() != 1 || reads != 2 || builds != 2 || liveTrees != 0 || ownershipError) {
        return 1;
    }
    cancelOnTreeRelease = &cancelled;
    const auto abandoned = call("symbol_search");
    if (!cancelled || !abandoned.isEmpty() || reads != 3 || builds != 3 || liveTrees != 0 || ownershipError) {
        return 1;
    }
    cancelled = false;
    cancelOnTreeRelease = nullptr;
    reads = builds = 0;
    args.insert("operation", "tests");
    if (search().value("status") != "empty" || reads != 2 || builds != 2 || liveTrees || ownershipError) {
        return 1;
    }
    const QJsonObject change { { "file", "a.py" }, { "target", "leaf" } };
    args = { { "operation", "callers" }, { "impact", true }, { "scope", scope },
             { "changes", QJsonArray { change, change } }, { "projectRoot", directory.path() } };
    const auto impact = search().value("evidence").toObject();
    if (impact.value("changes").toArray().size() != 2 || impact.value("impact").toArray().size() != 2 ||
        reads != 4 || builds != 4 || liveTrees || ownershipError) {
        return 1;
    }
    cancelOnTreeRelease = &cancelled;
    if (!call("symbol_search").isEmpty() || !cancelled || reads != 5 || builds != 5 || liveTrees || ownershipError) {
        return 1;
    }
    return 0;
}
