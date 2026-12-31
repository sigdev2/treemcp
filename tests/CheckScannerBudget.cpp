#include "LanguageRegistry.hpp"
#include "Matches.hpp"

#include "../third_party/tree-sitter/lib/src/alloc.h"
#include "../third_party/tree-sitter/lib/src/parser.h"

#include <barrier>
#include <csignal>
#include <cstdlib>
#include <limits>
#include <thread>

#ifdef _WIN32
#include <process.h>
#endif

namespace {

using namespace treemcp;

void expectedAbort(int)
{
#ifdef _WIN32
    // MinGW's debug _Exit wrapper references UCRT symbols missing from MSVCRT.
    ::_exit(0);
#else
    std::_Exit(0);
#endif
}

void require(bool condition)
{
    if (!condition) {
        std::abort();
    }
}

int states = 0;
int released = 0;

void checkHooks()
{
    ts_set_allocator(
        std::malloc,
        [](size_t count, size_t size) {
            ++states;
            return std::calloc(count, size);
        },
        std::realloc,
        [](void* buffer) {
            if (buffer) {
                ++released;
            }
            std::free(buffer);
        });
    const QStringList allocating { "cpp", "python", "rust", "ruby", "swift", "php", "haskell", "csharp" };
    const QStringList stateless { "javascript", "typescript", "tsx", "kotlin" };
    const auto& languages = LanguageRegistry::getLanguages();
    require(languages.size() == 16);
    for (const auto& entry : languages) {
        const auto& scanner = entry.language->external_scanner;
        const bool ownsState = allocating.contains(entry.id);
        require(bool(scanner.create) == (ownsState || stateless.contains(entry.id)));
        if (scanner.create) {
            states = released = 0;
            void* payload = scanner.create();
            require(bool(payload) == ownsState && states == int(ownsState));
            scanner.destroy(payload);
            require(ownsState ? released >= 1 : released == 0);
        }
    }
}

thread_local std::atomic_bool cancelled = false;
thread_local bool exhaust = false;
thread_local bool cancel = false;
std::barrier together(2);

void* create()
{
    if (exhaust) {
        // Charge more than 192 MiB while holding at most one small block at a time.
        for (int i = 0; i < 200; ++i) {
            ts_free(ts_malloc(1024 * 1024));
        }
    }
    if (cancel) {
        cancelled = true;
    } else {
        together.arrive_and_wait();
    }
    return LanguageRegistry::getLanguage("python")->language->external_scanner.create();
}

void checkParse(bool expensive, bool interrupt)
{
    const SearchStop stop { cancelled, std::chrono::steady_clock::time_point::max() };
    const auto* python = LanguageRegistry::getLanguage("python")->language;
    auto probe = *python;
    probe.external_scanner.create = create;
    exhaust = expensive;
    cancel = interrupt;
    // Large inputs cannot leave a parser holding the test-only language.
    const auto result = parseTree(QByteArray(5000, ' ') + "pass\n", &probe, stop);
    require(bool(result.tree) == (!expensive && !interrupt));
    require(result.error.contains("allocation budget") == expensive);
    require(cancelled.load() == interrupt);
    cancelled = false;
    for (const auto& language : LanguageRegistry::getLanguages()) {
        require(bool(parseTree({}, language.language, stop).tree));
    }
}

} // namespace

#ifdef TREEMCP_WRAP_CALLOC
extern "C" {
void* __real_calloc(size_t count, size_t size);
void* __wrap_calloc(size_t count, size_t size);
}

static bool failState = false;

void* __wrap_calloc(size_t count, size_t size)
{
    if (failState) {
        std::signal(SIGABRT, expectedAbort);
        return nullptr;
    }
    return __real_calloc(count, size);
}
#endif

int main(int argc, [[maybe_unused]] char** argv)
{
    if (argc > 1) {
        treemcp::installParseBudget();
#ifdef TREEMCP_WRAP_CALLOC
        if (QByteArrayView(argv[1]) == "oom") {
            const auto* python = treemcp::LanguageRegistry::getLanguage("python")->language;
            failState = true;
            python->external_scanner.create();
            return 1;
        }
#endif
        // A non-representable scanner request must fail before multiplication wraps.
        std::signal(SIGABRT, expectedAbort);
        ts_current_calloc(std::numeric_limits<size_t>::max() / 2 + 1, 2);
        return 1;
    }
    checkHooks();
    treemcp::installParseBudget();
    checkParse(false, true);
    std::thread worker(checkParse, true, false);
    checkParse(false, false);
    worker.join();
}
