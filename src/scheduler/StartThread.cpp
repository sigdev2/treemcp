#include "StartThread.hpp"

namespace treemcp {

std::jthread startThread(std::function<void()> job)
{
    return std::jthread(std::move(job));
}

} // namespace treemcp
