#include "StartThread.hpp"

#include <atomic>
#include <cstdio>
#include <cstdlib>
#include <system_error>

namespace {

int attempts = 0;
std::atomic_int started = 0;
std::atomic_int finished = 0;
const auto* setting = std::getenv("TREEMCP_TEST_THREAD_FAILURE");
const int failAt = setting ? std::atoi(setting) : 0;
const int report = std::atexit([] {
    if (setting) {
        std::fprintf(stderr, "Test threads %d/%d\n", started.load(), finished.load());
    }
});

} // namespace

namespace treemcp {

std::jthread startThread(std::function<void()> job)
{
    if (++attempts == failAt) {
        throw std::system_error(std::make_error_code(std::errc::resource_unavailable_try_again), "test thread start");
    }
    return std::jthread([job = std::move(job)] {
        ++started;
        job();
        ++finished;
    });
}

} // namespace treemcp
