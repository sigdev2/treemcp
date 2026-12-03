# Runtime and build baseline

Status: accepted.

Use C++20, C11 for vendored C sources, Qt Core 6.4.1 or newer and CMake 3.22 or newer.
QCoreApplication owns the main event loop. No Qt GUI, Widgets, QML, Network or
Concurrent module is linked by the production target.

Windows presets use a Qt MinGW kit and its matching compiler. Linux uses a Linux
Qt installation and native GCC/Ninja, including when invoked through WSL.
Platform/configuration presets have distinct build directories. Tool locations
come from PATH, environment variables or ignored local configuration files.

In stdio mode the Qt main thread dispatches requests, serializes replies and
enqueues them in publication order. A dedicated writer drains the queue to
stdout. See the [request lifecycle](../internals/lifecycle.md).

In one-shot mode, a successful `treemcp call` writes one UTF-8 JSON line to
stdout. Diagnostics, help, version and self-check output use stderr.

The style guide governs source conventions. Its general concurrency examples do
not override the project's requirement for controlled, bounded scheduling.
