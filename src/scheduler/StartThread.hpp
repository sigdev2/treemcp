#ifndef TREEMCP_STARTTHREAD_HPP
#define TREEMCP_STARTTHREAD_HPP

#include <functional>
#include <thread>

namespace treemcp {

std::jthread startThread(std::function<void()> job);

} // namespace treemcp
#endif // TREEMCP_STARTTHREAD_HPP
