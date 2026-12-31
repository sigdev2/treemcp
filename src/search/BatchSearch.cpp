#include "BatchSearch.hpp"

#include "LanguageRegistry.hpp"
#include "Matches.hpp"
#include "Tools.hpp"
#include "Workspace.hpp"
#include "WorkspaceFilter.hpp"

#include "Scheduler.hpp"
#include "SearchProfile.hpp"
#include <QJsonArray>
#include <QJsonDocument>
#include <QScopeGuard>
#include <QVarLengthArray>

#include <algorithm>
#include <map>
#include <mutex>
#include <optional>
#include <set>
#include <tuple>
#include <vector>

namespace treemcp {
namespace {

auto firstRange(const SearchMatch& match)
{
    if (match.captures.empty()) {
        return std::pair<uint32_t, uint32_t> {};
    }
    return std::pair { match.captures.front().start, match.captures.front().end };
}

struct MatchOrder {
    bool operator()(const SearchMatch& left, const SearchMatch& right) const
    {
        const auto pathOrder = left.pathBytes.compare(right.pathBytes);
        if (pathOrder) {
            return pathOrder < 0;
        }
        const auto lhs = std::pair { firstRange(left), left.pattern };
        const auto rhs = std::pair { firstRange(right), right.pattern };
        if (lhs != rhs) {
            return lhs < rhs;
        }
        const auto captureOrder = [](const MatchCapture& a, const MatchCapture& b) {
            return std::tie(a.start, a.end, a.name) < std::tie(b.start, b.end, b.name);
        };
        const auto& a = left.captures;
        const auto& b = right.captures;
        if (std::lexicographical_compare(a.begin(), a.end(), b.begin(), b.end(), captureOrder)) {
            return true;
        }
        return left.capturesTruncated < right.capturesTruncated &&
            !std::lexicographical_compare(b.begin(), b.end(), a.begin(), a.end(), captureOrder);
    }
};

struct Item {
    QString id;
    CompiledQuery compiled;
    QJsonObject error;
    std::multiset<SearchMatch, MatchOrder> best;
    // Count-only tail entries still consume both match limits until evicted.
    size_t pruned = 0;
    qsizetype textBytes = 0;
    int limit = 0;
    bool truncated = false;
    bool incomplete = false;
    bool syntaxErrors = false;

    static qsizetype captureBytes(const SearchMatch& match)
    {
        qsizetype bytes = 0;
        for (const auto& capture : match.captures) {
            bytes += capture.text.size();
        }
        return bytes;
    }

    void removeLast(qsizetype remaining)
    {
        SearchProfile::count(SearchProfile::Phase::BatchEvict);
        textBytes = remaining;
        best.erase(std::prev(best.end()));
    }

    void evict()
    {
        if (pruned) {
            --pruned;
        } else {
            removeLast(textBytes - captureBytes(*best.rbegin()));
        }
        truncated = true;
    }

    void trim(int byteLimit)
    {
        // Each text occurs twice on the wire. Keep the first match that cannot
        // fit so finish() stops there, even if the next item has tiny matches.
        // An earlier insertion cannot make the tail fit in this item. Other
        // items need their own prefixes since count evictions can free bytes.
        while (best.size() > 1 && 2 * textBytes >= byteLimit) {
            const auto remaining = textBytes - captureBytes(*best.rbegin());
            if (2 * remaining < byteLimit) {
                break;
            }
            removeLast(remaining);
            ++pruned;
        }
    }
};

bool acceptsFile(const LanguageDefinition& grammar, const QString& path)
{
    return std::any_of(grammar.extensions.begin(), grammar.extensions.end(), [&](const QString& suffix) {
        return path.endsWith(suffix);
    });
}

QString clipped(const QString& string)
{
    QString value = string.left(256);
    if (!value.isEmpty() && value.back().isHighSurrogate()) {
        value.chop(1);
    }
    return value;
}

struct Batch {
    static constexpr size_t DEFAULT_BUFFER_MATCHES = 16;
    static constexpr qsizetype BUFFER_BYTES = 64 * 1024;

    std::vector<Item> items;
    // The item vector is sized before compilation and never resized.
    std::map<const LanguageDefinition*, std::vector<Item*>> groups;
    const int maxMatches;
    const int byteLimit;
    const size_t bufferMatches;
    const SearchStop stop;
    std::mutex mutex;
    size_t retained = 0;
    int visited = 0;
    int read = 0;
    int parsed = 0;
    int builds = 0;
    int executions = 0;
    bool scopeIncomplete = false;
    std::set<std::pair<QString, QString>> diagnostics;

    Batch(size_t count, int limit, int responseBytes, SearchStop observer) :
            items(count),
            maxMatches(limit),
            byteLimit(responseBytes),
            bufferMatches(matchBufferSize()),
            stop(observer)
    {
    }

    static size_t matchBufferSize()
    {
#ifdef TREEMCP_SEARCH_PROFILE
        bool valid = false;
        const int configured = qEnvironmentVariableIntValue("TREEMCP_BATCH_BUFFER_MATCHES", &valid);
        if (valid && configured >= 1 && configured <= 64) {
            return static_cast<size_t>(configured);
        }
#endif
        return DEFAULT_BUFFER_MATCHES;
    }

    static qsizetype matchBytes(const SearchMatch& match)
    {
        qsizetype size = qsizetype { sizeof(SearchMatch) } + match.pathBytes.size() + 2 * match.path.size();
        for (const auto& capture : match.captures) {
            size += qsizetype { sizeof(MatchCapture) } + capture.text.size();
        }
        return size;
    }

    // Called under mutex. The global prefix always gives earlier items first claim on the budget.
    Item* overflowItem(Item& item)
    {
        if (item.best.size() + item.pruned == static_cast<size_t>(item.limit)) {
            return &item;
        }
        if (retained == static_cast<size_t>(maxMatches)) {
            return &*std::find_if(items.rbegin(), items.rend(), [](const Item& candidate) {
                return !candidate.best.empty();
            });
        }
        return nullptr;
    }

    using Prefix = std::tuple<Item*, QByteArray, std::pair<uint32_t, uint32_t>, uint16_t, bool>;

    // Called under mutex. Other workers can only tighten a full item's or batch's boundary.
    std::optional<Prefix> cutoffFor(Item& item)
    {
        if (Item* overflow = overflowItem(item)) {
            const auto& last = *overflow->best.rbegin();
            return Prefix { overflow, last.pathBytes, firstRange(last), last.pattern, !last.captures.empty() };
        }
        return std::nullopt;
    }

    void collect(Item& item, SearchMatch match)
    {
        Item* overflow = overflowItem(item);
        if (overflow && (overflow < &item || (overflow == &item && !MatchOrder {}(match, *item.best.rbegin())))) {
            item.truncated = true;
            return;
        }
        SearchProfile::count(SearchProfile::Phase::BatchInsert);
        item.textBytes += Item::captureBytes(match);
        item.best.insert(std::move(match));
        if (overflow) {
            overflow->evict();
        } else {
            ++retained;
        }
        item.trim(byteLimit);
    }

    void diagnostic(const QString& path, const QString& message)
    {
        diagnostics.emplace(clipped(path), clipped(message));
        if (diagnostics.size() > 16) {
            diagnostics.erase(std::prev(diagnostics.end()));
        }
    }

    // A file job reuses the storage across queries. Only flush and cutoff
    // updates touch shared results, both under the batch mutex.
    struct MatchBuffer {
        Batch& batch;
        QVarLengthArray<SearchMatch, 4> entries {};
        qsizetype bytes = 0;
        std::optional<Prefix> cutoff {};

        bool pastCutoff(Item* item, const QByteArray& path, const TSQueryMatch& match) const
        {
            if (!cutoff) {
                return false;
            }
            std::pair<uint32_t, uint32_t> range {};
            if (match.capture_count) {
                const auto node = match.captures[0].node;
                range = { ts_node_start_byte(node), ts_node_end_byte(node) };
            }
            // Equal empty capture lists are identical. A zero-width capture
            // at byte zero shares their range but sorts after the empty list.
            const bool captured = match.capture_count != 0;
            const auto prefix = std::tie(item, path, range, match.pattern_index, captured);
            return captured ? prefix > *cutoff : prefix >= *cutoff;
        }

        void flush(Item& item)
        {
            for (auto& entry : entries) {
                batch.collect(item, std::move(entry));
            }
            entries.clear();
            bytes = 0;
        }

        void append(Item& item, SearchMatch entry)
        {
            const auto size = batch.bufferMatches == 1 ? 0 : matchBytes(entry);
            const bool direct = batch.bufferMatches == 1 || size > BUFFER_BYTES;
            if (direct || static_cast<size_t>(entries.size()) == batch.bufferMatches || size > BUFFER_BYTES - bytes) {
                SearchProfile::Timer wait(SearchProfile::Phase::CollectLock);
                std::lock_guard lock(batch.mutex);
                wait.finish();
                flush(item);
                if (direct) {
                    batch.collect(item, std::move(entry));
                }
                cutoff = batch.cutoffFor(item);
            }
            if (!direct) {
                entries.push_back(std::move(entry));
                bytes += size;
            }
        }
    };

    void searchFile(const QString& path, const QByteArray& source)
    {
        const QByteArray pathBytes = path.toUtf8();
        Cursor cursor { nullptr, ts_query_cursor_delete };
        MatchBuffer buffer { *this };
        bool countedFile = false;
        for (const auto& [grammar, queries] : groups) {
            if (stop.requested()) {
                return;
            }
            if (!acceptsFile(*grammar, path)) {
                continue;
            }
            const auto [tree, parseError] = parseTree(source, grammar->language, stop);
            if (!tree) {
                if (!stop.requested()) {
                    std::lock_guard lock(mutex);
                    diagnostic(path, parseError);
                    for (auto* item : queries) {
                        item->incomplete = true;
                    }
                }
                continue;
            }
            const TSNode root = ts_tree_root_node(tree.get());
            {
                std::lock_guard lock(mutex);
                ++builds;
                buffer.cutoff = cutoffFor(*queries.front());
                if (!countedFile) {
                    ++parsed;
                    countedFile = true;
                }
            }
            for (size_t i = 0; i < queries.size(); ++i) {
                auto* item = queries[i];
                if (stop.requested()) {
                    return;
                }
                bool incomplete = false;
                bool skipped = false;
                const auto error = visitMatches(
                    root,
                    source,
                    item->compiled,
                    [&](const TSQueryMatch& match, bool) {
                        const SearchProfile::Timer collectTime(SearchProfile::Phase::Collect);
                        if (buffer.pastCutoff(item, pathBytes, match)) {
                            skipped = true;
                        } else {
                            SearchProfile::count(SearchProfile::Phase::BatchCopy);
                            buffer.append(*item, copyMatch(match, item->compiled.query.get(), source, path, pathBytes));
                        }
                        return true;
                    },
                    incomplete,
                    stop,
                    &cursor);
                SearchProfile::Timer wait(SearchProfile::Phase::CollectLock, !buffer.entries.empty());
                std::lock_guard lock(mutex);
                wait.finish();
                if (!buffer.entries.empty()) {
                    const SearchProfile::Timer collectTime(SearchProfile::Phase::Collect);
                    buffer.flush(*item);
                }
                ++executions;
                item->truncated |= skipped;
                item->syntaxErrors |= ts_node_has_error(root);
                item->incomplete |= incomplete || !error.isEmpty();
                if (!error.isEmpty()) {
                    diagnostic(path, error);
                }
                if (i + 1 < queries.size()) {
                    buffer.cutoff = cutoffFor(*queries[i + 1]);
                }
            }
        }
    }

    void scanFailure(const QString& path, const QString& message, ScanFailure failure)
    {
        std::lock_guard lock(mutex);
        diagnostic(path, message);
        if (failure != ScanFailure::File) {
            scopeIncomplete = true;
            return;
        }
        for (const auto& [grammar, queries] : groups) {
            if (acceptsFile(*grammar, path)) {
                for (auto* item : queries) {
                    item->incomplete = true;
                }
            }
        }
    }

    QJsonObject metadata(qsizetype& truncatedItems) const
    {
        QJsonArray entries;
        const bool expired = stop.requested();
        bool incomplete = scopeIncomplete || expired;
        for (const auto& item : items) {
            // Start with the actual flags for an empty prefix. Only completing
            // a whole item can turn its truncation flag back to false.
            const bool omitted = item.truncated || !item.best.empty();
            truncatedItems += omitted;
            incomplete |= item.incomplete;
            QJsonObject entry { { "id", item.id },
                                { "matches", QJsonArray {} },
                                { "incomplete", item.incomplete || scopeIncomplete || expired },
                                { "truncated", omitted },
                                { "hasSyntaxErrors", item.syntaxErrors } };
            if (!item.error.isEmpty()) {
                entry.insert("error", item.error);
            }
            entries.append(entry);
        }
        QJsonArray messages;
        for (const auto& [path, message] : diagnostics) {
            messages.append(QJsonObject { { "path", path }, { "message", message } });
        }
        return { { "items", entries },
                 { "diagnostics", messages },
                 { "truncated", truncatedItems != 0 },
                 { "incomplete", incomplete },
                 { "deadlineExceeded", expired },
                 { "stats",
                   QJsonObject { { "filesVisited", visited },
                                 { "filesRead", read },
                                 { "filesParsed", parsed },
                                 { "treeBuilds", builds },
                                 { "queryExecutions", executions } } } };
    }

    SingleFile::Result finish(const QJsonValue& id)
    {
        // A traversal timeout can leave useful hits. Give their bounded prefix a short
        // finalization window. Explicit cancellation still takes effect between entries.
        const auto now = std::chrono::steady_clock::now();
        const SearchStop outputStop { stop.cancelled, batchOutputDeadline(stop.deadline, now) };
#ifdef TREEMCP_SEARCH_PROFILE
        qsizetype retainedBytes = 0;
        for (const auto& item : items) {
            retainedBytes += item.textBytes;
        }
        SearchProfile::bufferBytes("batchTextBytes", retainedBytes);
#endif
        qsizetype truncatedItems = 0;
        QJsonObject data = metadata(truncatedItems);
        // Charge the empty envelope (including LF), then each entry in both structured and escaped text content.
        qsizetype remaining =
            byteLimit - SearchProfile::compactJson(QJsonDocument(Tools::dataReply(id, data))).size() - 1;
        if (remaining < 0) {
            return QStringLiteral("Batch metadata exceeds maxResponseBytes");
        }
        QJsonArray entries = data.value("items").toArray();
        bool full = false;
        bool incomplete = false;
        for (qsizetype i = 0; i < entries.size(); ++i) {
            auto& item = items[static_cast<size_t>(i)];
            QJsonArray matches;
            for (const auto& match : item.best) {
                if (outputStop.requested()) {
                    item.truncated = true;
                    break;
                }
                // Both wire representations repeat every capture name. Check this lower bound
                // before expanding the borrowed names into JSON strings.
                if (!full && 2 * match.captureNameBytes() <= remaining) {
                    const auto entry = match.json();
                    const auto bytes = SearchProfile::compactJson(QJsonDocument(entry));
                    item.truncated |= match.clipped();
                    const bool completes =
                        !item.truncated && static_cast<size_t>(matches.size() + 1) == item.best.size();
                    // Changing true to false costs one byte in each copy of the
                    // item flag, plus the aggregate flag on the last completion.
                    const auto flagBytes = completes ? (truncatedItems == 1 ? 4 : 2) : 0;
                    // Compact JSON already escapes control bytes. Only quotes and
                    // backslashes expand when the same UTF-8 is embedded as text.
                    const qsizetype cost = 2 * bytes.size() + bytes.count('"') + bytes.count('\\') +
                        (matches.isEmpty() ? 0 : 2) + flagBytes;
                    if (cost <= remaining) {
                        remaining -= cost;
                        truncatedItems -= completes;
                        matches.append(entry);
                        continue;
                    }
                }
                full = true;
                item.truncated = true;
                break;
            }
            auto entry = entries.at(i).toObject();
            entry.insert("matches", matches);
            entry.insert("truncated", item.truncated);
            entries[i] = entry;
        }
        const bool expired = stop.requested();
        for (qsizetype i = 0; i < entries.size(); ++i) {
            auto entry = entries.at(i).toObject();
            const bool partial = scopeIncomplete || expired || entry.value("incomplete").toBool();
            entry.insert("incomplete", partial);
            entries[i] = entry;
            incomplete |= partial;
        }
        data.insert("items", entries);
        data.insert("truncated", truncatedItems != 0);
        data.insert("incomplete", incomplete);
        data.insert("deadlineExceeded", expired);
        return data;
    }
};

QStringList strings(const QJsonValue& value)
{
    QStringList list;
    for (const auto entry : value.toArray()) {
        list.append(entry.toString());
    }
    return list;
}

} // namespace

QString validateBatch(const QJsonObject& arguments)
{
    const auto queries = arguments.value("queries").toArray();
    qsizetype bytes = 0;
    QSet<QString> ids;
    for (const auto query : queries) {
        const auto object = query.toObject();
        const auto itemId = object.value("id").toString();
        if (ids.contains(itemId)) {
            return QStringLiteral("Duplicate batch query ID");
        }
        ids.insert(itemId);
        bytes += object.value("query").toString().toUtf8().size();
    }
    if (bytes > 256 * 1024) {
        return QStringLiteral("Aggregate query text exceeds 256 KiB");
    }

    for (const auto& path : strings(arguments.value("paths"))) {
        if (!validSelector(path)) {
            return QStringLiteral("Expected a relative workspace path");
        }
    }
    return {};
}

SingleFile::Result batchSearch(
    const QJsonValue& id,
    const QJsonObject& arguments,
    const Workspace& workspace,
    const SearchStop& stop,
    Scheduler& scheduler,
    FileJobs& files)
{
    const auto queries = arguments.value("queries").toArray();
    const SearchStop fileStop { stop.cancelled, stop.deadline, &files.stopSignal() };
    PreparedGlobs globs;
    const auto globError = globs.prepare(strings(arguments.value("include")), strings(arguments.value("exclude")), [&] {
        return fileStop.requested();
    });
    if (!globError.isEmpty()) {
        return globError;
    }
    Batch batch(
        static_cast<size_t>(queries.size()),
        arguments.value("maxTotalMatches").toInt(),
        arguments.value("maxResponseBytes").toInt(),
        fileStop);
    FileScope scope { strings(arguments.value("paths")), {}, {}, {} };
    for (qsizetype i = 0; i < queries.size(); ++i) {
        const auto object = queries.at(i).toObject();
        auto& item = batch.items[static_cast<size_t>(i)];
        item.id = object.value("id").toString();
        item.limit = object.value("maxMatches").toInt();
        const auto* grammar = LanguageRegistry::getLanguage(object.value("language").toString());
        if (!grammar) {
            item.error.insert("message", QStringLiteral("Unknown language"));
        } else if (!batch.stop.requested()) {
            const auto compilation = item.compiled.compile(grammar->language, object.value("query").toString(), stop);
            if (const auto* error = std::get_if<QueryDiagnostic>(&compilation)) {
                item.error = { { "byteOffset", error->byteOffset }, { "message", clipped(error->message) } };
            } else if (std::get<QueryStatus>(compilation) == QueryStatus::Compiled) {
                batch.groups[grammar].push_back(&item);
                scope.extensions.append(grammar->extensions);
            }
        }
        item.incomplete = !item.error.isEmpty() || batch.stop.requested();
    }
    scope.extensions.removeDuplicates();
    const ScanOptions limits { arguments.value("maxFiles").toInt(),
                               [&]() { return scope.extensions.isEmpty() || fileStop.requested(); },
                               &globs };
    const auto search = [&batch, &fileStop](const QString& path, SelectedFile file) {
        if (fileStop.requested()) {
            return;
        }
        const auto read = std::move(file).read([&] { return fileStop.requested(); });
        if (const auto* problem = std::get_if<QString>(&read)) {
            batch.scanFailure(path, *problem, ScanFailure::File);
            return;
        }
        {
            std::lock_guard lock(batch.mutex);
            ++batch.read;
        }
        if (const auto* source = std::get_if<QByteArray>(&read)) {
            batch.searchFile(path, *source);
        }
    };
    auto cleanup = qScopeGuard([&] {
        scheduler.cancelFiles(files);
        scheduler.joinFiles(files);
    });
    const auto error = scanWorkspace(
        workspace,
        scope,
        [&](const QString& path, SelectedFile selected) {
            // For short batches on tiny files the queue round trip can cost
            // more than the queries. Borrow only an idle slot.
            const auto workers = scheduler.workerCount();
            if ((workers == 1 || queries.size() <= 2) && selected.node.smallFileHint(workers) &&
                scheduler.tryRunFileInline(files, fileStop, [&] { search(path, std::move(selected)); }))
            {
                ++batch.visited;
                return true;
            }
            auto file = std::make_shared<SelectedFile>(std::move(selected));
            const bool admitted = scheduler.submitFile(files, fileStop, [search, path, file = std::move(file)] {
                search(path, std::move(*file));
            });
            if (admitted) {
                ++batch.visited;
            }
            return admitted;
        },
        [&](const QString& path, const QString& message, ScanFailure failure) {
            batch.scanFailure(path, message, failure);
        },
        limits);
    if (stop.requested()) {
        scheduler.cancelFiles(files);
    }
    scheduler.joinFiles(files);
    cleanup.dismiss();
    scheduler.rethrowFileError(files);
    if (stop.cancelled.load()) {
        return QStringLiteral("Batch cancelled");
    }
    if (!error.isEmpty()) {
        return error;
    }
    return batch.finish(id);
}

} // namespace treemcp
