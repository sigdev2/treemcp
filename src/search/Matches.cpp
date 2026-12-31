#include "Matches.hpp"
#include "SearchProfile.hpp"

#include <QJsonArray>
#include <QScopeGuard>
#include <QStringDecoder>

#include <algorithm>
#include <cstdlib>
#include <limits>

#if defined(__GLIBC__)
#include <malloc.h>
#endif

namespace treemcp {
namespace {

// Tree-sitter requires successful allocations. Count cumulative requests,
// including reallocations, and stop cooperatively at parser checkpoints.
// No allocation header or ownership information survives the parse.
constexpr size_t PARSE_BUDGET = 192 * 1024 * 1024;
thread_local size_t* remaining = nullptr;

void* account(void* ptr, size_t bytes)
{
    if (!ptr && bytes) {
        std::abort(); // Same allocation failure contract as Tree-sitter.
    }
    if (remaining) {
        *remaining -= std::min(*remaining, bytes);
    }
    return ptr;
}

QJsonObject range(uint32_t start, uint32_t end, TSPoint first, TSPoint last)
{
    return { { "startByte", qint64 { start } },    { "endByte", qint64 { end } },
             { "startRow", qint64 { first.row } }, { "startColumn", qint64 { first.column } },
             { "endRow", qint64 { last.row } },    { "endColumn", qint64 { last.column } } };
}

} // namespace

void installParseBudget()
{
    ts_set_allocator(
        [](size_t size) { return account(std::malloc(size), size); },
        [](size_t n, size_t size) {
            if (n && size > std::numeric_limits<size_t>::max() / n) {
                std::abort();
            }
            return account(std::calloc(n, size), n * size);
        },
        [](void* ptr, size_t size) { return account(std::realloc(ptr, size), size); },
        std::free);
}

TSRange sourceRange(TSNode node)
{
    return { ts_node_start_point(node), ts_node_end_point(node), ts_node_start_byte(node), ts_node_end_byte(node) };
}

QJsonObject nodeRange(const TSRange& span)
{
    return range(span.start_byte, span.end_byte, span.start_point, span.end_point);
}

QJsonObject nodeRange(TSNode node)
{
    return nodeRange(sourceRange(node));
}

ParsedTree parseTree(const QByteArray& source, const TSLanguage* language, const SearchStop& stop)
{
    const SearchProfile::Timer parse(SearchProfile::Phase::Parse);
    size_t available = PARSE_BUDGET;
    remaining = &available;
    const auto finish = qScopeGuard([&] {
        remaining = nullptr;
#if defined(__GLIBC__)
        // A budget abort frees a large parser stack in a worker arena.
        // Return its unused pages after the parser and tree have been destroyed.
        if (!available) {
            malloc_trim(0);
        }
#endif
#ifdef TREEMCP_SEARCH_PROFILE
        SearchProfile::bufferBytes("parseAllocationBytes", static_cast<qsizetype>(PARSE_BUDGET - available));
#endif
    });
    // Reuse only a reset parser on this thread. Move it out while parsing so
    // cancellation, failure and exceptions all destroy any resumable state.
    thread_local Parser idle { nullptr, ts_parser_delete };
    thread_local size_t allocated = 0;
    const bool small = source.size() <= 4096;
    Parser parser = std::move(idle);
    if (!small || !parser) {
        parser.reset(ts_parser_new());
        allocated = 0;
    }
    Tree tree { nullptr, ts_tree_delete };
    if (!parser || (ts_parser_language(parser.get()) != language && !ts_parser_set_language(parser.get(), language))) {
        return { std::move(tree), QStringLiteral("Cannot parse source") };
    }
    struct Input {
        QByteArrayView bytes;
        const SearchStop& stop;
    } state { source, stop };
    const TSInput input { &state,
                          [](void* payload, uint32_t offset, TSPoint, uint32_t* count) -> const char* {
                              const auto& data = *static_cast<const Input*>(payload);
                              const auto view = data.bytes;
                              if (offset >= view.size() || data.stop.requested()) {
                                  *count = 0;
                                  return nullptr;
                              }
                              *count = static_cast<uint32_t>(std::min<qsizetype>(65536, view.size() - offset));
                              return view.data() + offset;
                          },
                          TSInputEncodingUTF8,
                          nullptr };
    const TSParseOptions options { &state, [](TSParseState* progress) {
                                      return !*remaining ||
                                          static_cast<const Input*>(progress->payload)->stop.requested();
                                  } };
    tree.reset(ts_parser_parse_with_options(parser.get(), nullptr, input, options));
    if (!available) {
        tree.reset();
        return { std::move(tree), QStringLiteral("Source exceeds parser allocation budget") };
    }
    if (!tree || stop.requested()) {
        tree.reset();
        return { std::move(tree), QStringLiteral("Cannot parse source") };
    }
    // A successful parse resets the pinned runtime, including the external
    // scanner. Bound retained scratch space by cumulative allocation requests.
    allocated += PARSE_BUDGET - available;
    if (small && allocated <= 1024 * 1024 && !stop.requested()) {
        idle = std::move(parser);
    }
    return { std::move(tree), {} };
}

SearchMatch copyMatch(
    const TSQueryMatch& match,
    const TSQuery* query,
    QByteArrayView source,
    const QString& path,
    const QByteArray& pathBytes)
{
    constexpr uint32_t MAX_CAPTURES = 64;
    constexpr uint32_t MAX_TEXT_BYTES = 1024;
    SearchMatch entry { path, pathBytes, match.pattern_index, match.capture_count > MAX_CAPTURES, {} };
    const auto count = std::min<uint32_t>(match.capture_count, MAX_CAPTURES);
    entry.captures.reserve(count);
    for (uint32_t i = 0; i < count; ++i) {
        const auto& capture = match.captures[i];
        const auto node = capture.node;
        const auto start = ts_node_start_byte(node);
        const auto end = ts_node_end_byte(node);
        const auto size = end - start;
        auto length = std::min(size, MAX_TEXT_BYTES);
        while (length < size && (static_cast<unsigned char>(source[start + length]) & 0xc0U) == 0x80U) {
            --length;
        }
        uint32_t nameSize = 0;
        const char* name = ts_query_capture_name_for_id(query, capture.index, &nameSize);
        entry.captures.push_back({ { name, nameSize },
                                   start,
                                   end,
                                   ts_node_start_point(node),
                                   ts_node_end_point(node),
                                   QByteArray(source.data() + start, length) });
    }
    return entry;
}

qsizetype SearchMatch::captureNameBytes() const
{
    qsizetype bytes = 0;
    for (const auto& capture : captures) {
        bytes += capture.name.size();
    }
    return bytes;
}

bool SearchMatch::clipped() const
{
    return capturesTruncated || std::any_of(captures.begin(), captures.end(), [](const MatchCapture& capture) {
               return capture.text.size() < capture.end - capture.start;
           });
}

QJsonObject SearchMatch::json() const
{
    QJsonArray entries;
    for (const auto& capture : captures) {
        QStringDecoder decoder(QStringDecoder::Utf8, QStringDecoder::Flag::ConvertInitialBom);
        const QString text = decoder.decode(capture.text);
        entries.append(
            QJsonObject { { "name", QString::fromUtf8(capture.name) },
                          { "range", range(capture.start, capture.end, capture.startPoint, capture.endPoint) },
                          { "text", text },
                          { "textTruncated", capture.text.size() < capture.end - capture.start } });
    }
    QJsonObject entry { { "patternIndex", pattern },
                        { "captures", entries },
                        { "capturesTruncated", capturesTruncated } };
    if (!path.isEmpty()) {
        entry.insert("path", path);
    }
    return entry;
}

QString visitMatches(
    TSNode root,
    QByteArrayView source,
    const CompiledQuery& compiled,
    const std::function<bool(const TSQueryMatch&, bool cursorIncomplete)>& visit,
    bool& incomplete,
    const SearchStop& stop,
    Cursor* reusable)
{
    const SearchProfile::Timer query(SearchProfile::Phase::Query);
    // The pinned runtime records up to three captures per visited node, but the C API
    // exposes only a 16-bit capture count. Guard repeated captures before it can wrap.
    constexpr uint32_t MAX_REPEAT_TREE_NODES = std::numeric_limits<uint16_t>::max() / 3;
    if (compiled.hasRepeatedCapture && ts_node_descendant_count(root) > MAX_REPEAT_TREE_NODES) {
        return QStringLiteral("Source tree exceeds the node limit for repeated captures");
    }
    // exec_with_options resets the capture pool, traversal and limit flags.
    // A caller may lend a cursor exclusively for sequential visits.
    Cursor local { nullptr, ts_query_cursor_delete };
    auto& cursor = reusable && !compiled.hasRepeatedCapture ? *reusable : local;
    if (!cursor) {
        cursor.reset(ts_query_cursor_new());
    }
    if (!cursor) {
        return QStringLiteral("Cannot allocate query cursor");
    }
    ts_query_cursor_set_match_limit(cursor.get(), 256);
    const SearchStop* observer = &stop;
    const TSQueryCursorOptions options {
        &observer,
        [](TSQueryCursorState* state) { return (*static_cast<const SearchStop* const*>(state->payload))->requested(); }
    };
    ts_query_cursor_exec_with_options(cursor.get(), compiled.query.get(), root, &options);
    TSQueryMatch match {};
    while (ts_query_cursor_next_match(cursor.get(), &match)) {
        if (stop.requested()) {
            break;
        }
        const auto& predicates = compiled.predicates.at(match.pattern_index);
        if (!std::all_of(predicates.begin(), predicates.end(), [&](const Predicate& p) {
                return !stop.requested() && p.accepts(match, source, stop);
            }))
        {
            continue;
        }
        if (!visit(match, ts_query_cursor_did_exceed_match_limit(cursor.get()))) {
            break;
        }
    }
    incomplete |= ts_query_cursor_did_exceed_match_limit(cursor.get()) || stop.requested();
    return {};
}

} // namespace treemcp
