#include "DeclarationSource.hpp"
#include "Definitions.hpp"
#include "LanguageRegistry.hpp"
#include "Matches.hpp"

#include <QSemaphore>

#include <cstdio>
#include <future>

namespace {

using namespace treemcp;
using Clock = std::chrono::steady_clock;

bool compiled(const QueryCompilation& result)
{
    const auto* status = std::get_if<QueryStatus>(&result);
    return status && *status == QueryStatus::Compiled;
}

#ifdef TREEMCP_WRAP_QUERY
QSemaphore nativeStarted;
QSemaphore nativeRelease;
bool blockNative = false;
int nativeCalls = 0;
int predicateReads = 0;
int quantifierReads = 0;
int literalReads = 0;
std::atomic_bool* cancelDuringLiterals = nullptr;
#endif

bool compareQuantifiers(const TSLanguage* language, const SearchStop& stop)
{
    for (const auto& source : {
             QStringLiteral("(identifier) @a\n(integer) @b"),
             QStringLiteral("(identifier) @same\n(integer) @same"),
             QStringLiteral("(list (identifier)+ @many)\n(integer) @n"),
             QStringLiteral("(integer) @n\n(list (identifier)* @many)"),
             QStringLiteral("[(identifier) @a (integer) @a]"),
             QStringLiteral("[(list (identifier)+ @a) (integer) @a]"),
             QStringLiteral("(list (identifier)? @maybe)"),
             QStringLiteral("(list (identifier) @same (identifier) @same)"),
             QStringLiteral("(identifier) @same @same"),
             QStringLiteral("((identifier) @a (#eq? @a \"sample\"))"),
         }) {
        CompiledQuery query;
        if (!compiled(query.compile(language, source, stop))) {
            std::fprintf(stderr, "Cannot compile fixture: %s\n", qPrintable(source));
            return false;
        }
        bool repeated = false;
        for (uint32_t pattern = 0; pattern < ts_query_pattern_count(query.query.get()); ++pattern) {
            for (uint32_t id = 0; id < ts_query_capture_count(query.query.get()); ++id) {
                const auto q = ts_query_capture_quantifier_for_id(query.query.get(), pattern, id);
                repeated |= q == TSQuantifierZeroOrMore || q == TSQuantifierOneOrMore;
            }
        }
        if (query.hasRepeatedCapture != repeated) {
            return false;
        }
    }
    return true;
}

bool patternAnalysis(const TSLanguage* language, const SearchStop& stop)
{
    CompiledQuery query;
    const auto flat = QStringLiteral("((identifier) @n (#eq? @n \"x\"))\n(integer) @i");
    if (!compiled(query.compile(language, flat, stop)) || ts_query_pattern_count(query.query.get()) != 2 ||
        query.predicates.at(0).size() != 1 || !query.predicates.at(1).isEmpty()) {
        return false;
    }
    for (uint32_t i = 0; i < 2; ++i) {
        const auto* native = query.query.get();
        if (!ts_query_is_pattern_rooted(native, i) || ts_query_is_pattern_non_local(native, i) ||
            ts_query_is_pattern_guaranteed_at_step(native, ts_query_start_byte_for_pattern(native, i))) {
            return false;
        }
    }
    // Siblings need the repetition analysis even without a parent step.
    if (!compiled(query.compile(language, "((identifier) @a (identifier) @b)", stop)) ||
        ts_query_is_pattern_rooted(query.query.get(), 0) || !ts_query_is_pattern_non_local(query.query.get(), 0)) {
        return false;
    }
    // A simple first pattern must not hide an impossible parent/child pair.
    const auto invalid = QStringLiteral("(identifier) @x (integer (identifier))");
    const auto result = query.compile(language, invalid, stop);
    const auto* error = std::get_if<QueryDiagnostic>(&result);
    return error && error->byteOffset == invalid.lastIndexOf("(identifier)") && !query.query;
}

bool definitionTemplates(const TSLanguage* language, const SearchStop& stop)
{
    const QByteArray source = "def alpha(): pass\ndef beta(): pass\n";
    const auto [tree, parseError] = parseTree(source, language, stop);
    if (!tree) {
        return false;
    }
    QJsonObject plan { { "language", "python" }, { "kinds", QJsonArray { "function" } }, { "maxMatches", 1 } };
#ifdef TREEMCP_WRAP_QUERY
    const int before = nativeCalls;
#endif
    const std::atomic_bool cancelled = true;
    const SearchStop stopped { cancelled, Clock::time_point::max() };
    const Definitions::Search interrupted(plan, *LanguageRegistry::getLanguage("python"), stopped);
    if (interrupted.results().front().query) {
        return false;
    }
    for (const QString& name : { QStringLiteral("alpha"), QStringLiteral("beta") }) {
        plan.insert("name", name);
        Definitions::Search search(plan, *LanguageRegistry::getLanguage("python"), stop);
        if (!search.collect(ts_tree_root_node(tree.get()), source, "example.py").isEmpty()) {
            return false;
        }
        const auto& item = search.results().front();
        if (!item.query || item.partial || item.clipped || !item.error.isEmpty() || item.names.size() != 1 ||
            item.names.first().toObject().value("name") != name) {
            return false;
        }
    }
#ifdef TREEMCP_WRAP_QUERY
    if (nativeCalls != before + 1) {
        return false;
    }
#endif
    return true;
}

bool sourceTemplates(const TSLanguage* language, const SearchStop& stop)
{
    const QByteArray source = "value = 42\n";
    const auto [tree, error] = parseTree(source, language, stop);
    if (!tree) {
        return false;
    }
    const auto root = ts_tree_root_node(tree.get());
    QJsonObject plan { { "language", "python" }, { "kinds", QJsonArray { "variable" } }, { "maxMatches", 1 } };
#ifdef TREEMCP_WRAP_QUERY
    const int before = nativeCalls;
#endif
    Definitions::Search search(plan, *LanguageRegistry::getLanguage("python"), stop);
    if (!search.collect(root, source, "bindings.py").isEmpty() || search.results().front().names.size() != 1) {
        return false;
    }
    QJsonObject selector { { "language", "python" }, { "kind", "variable" }, { "target", "value" } };
    for (int i = 0; i < 16; ++i) {
        const auto path = QStringLiteral("file%1.py").arg(i);
        selector.insert("file", path);
        const auto rows = declarationSources(root, source, { selector }, 128, stop);
        if (rows.size() != 1 || rows.first().value("status") != "complete" ||
            rows.first().value("source").toObject().value("path") != path) {
            return false;
        }
    }
#ifdef TREEMCP_WRAP_QUERY
    if (nativeCalls != before + 1) {
        return false;
    }
#endif
    return true;
}

bool cursorReuse(const TSLanguage* language, const SearchStop& stop)
{
    Cursor cursor { nullptr, ts_query_cursor_delete };
    const auto run = [&](const QByteArray& source, const QString& pattern, bool early, int expected) {
        CompiledQuery query;
        const auto [tree, parseError] = parseTree(source, language, stop);
        if (!tree || !compiled(query.compile(language, pattern, stop))) {
            return false;
        }
        bool incomplete = false;
        int hits = 0;
        const auto error = visitMatches(
            ts_tree_root_node(tree.get()),
            source,
            query,
            [&](const TSQueryMatch& match, bool) {
                ++hits;
                return !early && match.capture_count == 1;
            },
            incomplete,
            stop,
            &cursor);
        return cursor && error.isEmpty() && !incomplete && hits == expected;
    };
    // The first walk stops with matches outstanding. Both its tree and query
    // are destroyed before reusing the cursor for a different grammar rule.
    return run("a = b + c", "(identifier) @id", true, 1) && run("x = 1 + 2", "(integer) @number", false, 2) &&
        run("y = 0", "((identifier) @id (#eq? @id \"a\"))", false, 0);
}

bool captureLimit(const TSLanguage* language, const SearchStop& stop)
{
    CompiledQuery query;
    if (!compiled(query.compile(language, "(identifier) @short\n(list (integer)+ @repeat)", stop))) {
        return false;
    }
    QByteArray source = "value\n";
    for (int i = 0; i < 10921; ++i) {
        source.append("1\n");
    }
    for (uint32_t count : { 21845U, 21846U }) {
        const auto [tree, parseError] = parseTree(source, language, stop);
        if (!tree) {
            return false;
        }
        const auto root = ts_tree_root_node(tree.get());
        if (ts_node_descendant_count(root) != count) {
            return false;
        }
        int hits = 0;
        bool incomplete = false;
        const auto error = visitMatches(root, source, query, [&](const TSQueryMatch&, bool) {
            ++hits;
            return true;
        }, incomplete, stop);
        if (count == 21845 ? (hits != 1 || !error.isEmpty() || incomplete) : (hits != 0 || error.isEmpty())) {
            return false;
        }
        source.append("# one more node\n");
    }
    return true;
}

#ifdef TREEMCP_WRAP_QUERY
bool interruptedCompilation(const TSLanguage* language)
{
    std::atomic_bool cancelled = false;
    const SearchStop stop { cancelled, Clock::time_point::max() };
    CompiledQuery query;
    const int before = nativeCalls;
    const auto stopped = [](const QueryCompilation& result) {
        const auto* status = std::get_if<QueryStatus>(&result);
        return status && *status == QueryStatus::Interrupted;
    };
    if (!stopped(query.compile(language, "(identifier)", { cancelled, Clock::now() })) || nativeCalls != before) {
        return false;
    }
    blockNative = true;
    const int beforePostprocess = predicateReads;
    auto result = std::async(std::launch::async, [&] { return query.compile(language, "(identifier)", stop); });
    const bool entered = nativeStarted.tryAcquire(1, 2000);
    cancelled = true;
    nativeRelease.release();
    if (!stopped(result.get()) || !entered || predicateReads != beforePostprocess || query.query) {
        return false;
    }
    blockNative = false;
    cancelled = false;
    literalReads = 0;
    cancelDuringLiterals = &cancelled;
    const auto large = "((identifier) @x (#any-of? @x" + QStringLiteral(" \"yes\"").repeated(512) + "))";
    const auto postprocess = query.compile(language, large, stop);
    cancelDuringLiterals = nullptr;
    if (!stopped(postprocess) || literalReads < 20 || literalReads > 20 + 64) {
        return false;
    }
    cancelled = false;
    const int beforeQuantifiers = quantifierReads;
    QString differentNames;
    for (int i = 0; i < 1000; ++i) {
        differentNames += QStringLiteral("(identifier) @name%1\n").arg(i);
    }
    return compiled(query.compile(language, differentNames, stop)) && quantifierReads == beforeQuantifiers &&
        ts_query_pattern_count(query.query.get()) == 1000;
}
#endif

} // namespace

#ifdef TREEMCP_WRAP_QUERY
extern "C" {
TSQuery* __real_ts_query_new(const TSLanguage*, const char*, uint32_t, uint32_t*, TSQueryError*);
TSQuery* __wrap_ts_query_new(const TSLanguage*, const char*, uint32_t, uint32_t*, TSQueryError*);
const TSQueryPredicateStep* __real_ts_query_predicates_for_pattern(const TSQuery*, uint32_t, uint32_t*);
const TSQueryPredicateStep* __wrap_ts_query_predicates_for_pattern(const TSQuery*, uint32_t, uint32_t*);
TSQuantifier __real_ts_query_capture_quantifier_for_id(const TSQuery*, uint32_t, uint32_t);
TSQuantifier __wrap_ts_query_capture_quantifier_for_id(const TSQuery*, uint32_t, uint32_t);
const char* __real_ts_query_string_value_for_id(const TSQuery*, uint32_t, uint32_t*);
const char* __wrap_ts_query_string_value_for_id(const TSQuery*, uint32_t, uint32_t*);
}

TSQuery* __wrap_ts_query_new(
    const TSLanguage* language, const char* source, uint32_t length, uint32_t* offset, TSQueryError* error)
{
    ++nativeCalls;
    if (blockNative) {
        nativeStarted.release();
        nativeRelease.acquire();
    }
    return __real_ts_query_new(language, source, length, offset, error);
}

const TSQueryPredicateStep* __wrap_ts_query_predicates_for_pattern(const TSQuery* query, uint32_t pattern, uint32_t* n)
{
    ++predicateReads;
    return __real_ts_query_predicates_for_pattern(query, pattern, n);
}

TSQuantifier __wrap_ts_query_capture_quantifier_for_id(const TSQuery* query, uint32_t pattern, uint32_t id)
{
    ++quantifierReads;
    return __real_ts_query_capture_quantifier_for_id(query, pattern, id);
}

const char* __wrap_ts_query_string_value_for_id(const TSQuery* query, uint32_t id, uint32_t* n)
{
    if (cancelDuringLiterals && ++literalReads == 20) {
        cancelDuringLiterals->store(true);
    }
    return __real_ts_query_string_value_for_id(query, id, n);
}
#endif

int main()
{
    installParseBudget();
    const auto* language = LanguageRegistry::getLanguage("python")->language;
    const std::atomic_bool cancelled = false;
    const SearchStop stop { cancelled, Clock::time_point::max() };
    if (!cursorReuse(language, stop)) {
        std::fputs("Cursor retained state across trees or queries\n", stderr);
        return 1;
    }
    if (!definitionTemplates(language, stop) || !sourceTemplates(language, stop)) {
        std::fputs("Definition template reuse or request isolation failed\n", stderr);
        return 1;
    }
    if (!patternAnalysis(language, stop)) {
        std::fputs("Unexpected pattern analysis or structural error offset\n", stderr);
        return 1;
    }
    if (!compareQuantifiers(language, stop) || !captureLimit(language, stop)) {
        std::fputs("Quantifier or tree size boundary check failed\n", stderr);
        return 1;
    }
    CompiledQuery query;
    const auto text = QString::fromUtf8("; \xc3\xa9\n((identifier) @one (#eq? @missing \"x\"))");
    const auto result = query.compile(language, text, stop);
    const auto* error = std::get_if<QueryDiagnostic>(&result);
    if (!error || error->byteOffset != text.toUtf8().indexOf("missing")) {
        std::fputs("Invalid UTF-8 byte offset in unknown capture diagnostic\n", stderr);
        return 1;
    }
#ifdef TREEMCP_WRAP_QUERY
    if (!interruptedCompilation(language)) {
        std::fputs("Compilation interruption check failed\n", stderr);
        return 1;
    }
#endif
    return 0;
}
