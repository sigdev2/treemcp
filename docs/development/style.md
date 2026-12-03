# C++ conventions

Use C++20, Qt Core and clang-format **15** with the repository's
[formatter configuration](../../.clang-format). Run
`powershell -NoProfile -ExecutionPolicy Bypass -File scripts/format.ps1 -Check`
from the checkout. Omit `-Check` to format. Keep vendored files byte-identical
to their reviewed hashes. Apply `treemcp_set_warnings` to each project C++
target and fix warnings in all build configurations.

## Names and declarations

| Kind | Convention |
| --- | --- |
| Types, aliases and scoped enum members | UpperCamelCase. Treat abbreviations as words. Prefer scoped enums. For required implicit integer conversion, use an uppercase unscoped enum with enum-prefixed members. |
| Static constants | UPPER_SNAKE_CASE. Use static constexpr for compile-time class constants and define other static const members in the implementation. |
| Variables and functions | lowerCamelCase. Omit type and storage prefixes. Keep foreign API names intact. Use get/set for properties and is/has for booleans. |
| Files and namespaces | Match class and free-function namespace names to the file. Use a short lowercase word for a module namespace and UpperCamelCase for a group of free functions. |
| Qt | Use UpperCamelCase for object names. Name a signal for the event and its handler with an on prefix. |

- Order sections public, signals, protected, private. In public and protected sections, put static constants and methods before constructors, destructor and other methods. In private, place constants before variables and data before methods, static first within each group. Keep fields private except in plain data structs.
- Mark constructors and conversion operators explicit unless implicit conversion is justified. Mark overrides with both virtual and override. Initialize scalar fields and pointers, and order constructor initializers by declaration. Mark fields fixed at construction const when the type does not need value assignment.
- Include the matching header first, then project, Qt/third-party, and standard/system headers in separate groups. Use quotes for project headers, forward declarations for pointer/reference-only dependencies, and `TREEMCP_` include guards. Keep file-local helpers and constants in an unnamed namespace in the implementation. Keep namespace imports out of headers.
- Prefer early returns. Keep assignment and declarations outside conditions. Split deeply nested conditions and ternaries while preserving short-circuit evaluation. Use braces for control flow and explicit parentheses for mixed logical and bitwise operations. List every enumerator in an exhaustive switch so a new value triggers a warning.
- Use explicit null comparisons, named casts and const methods for observers. Explain unavoidable reinterpret or const casts. Pass expensive read-only arguments by const reference. Name unused parameters only in declarations and mark platform-dependent uses with `[[maybe_unused]]`. Reserve `auto` for obvious or cumbersome types.

## Ownership, callbacks and threads

Raw pointers borrow. Prefer unique ownership, shared ownership only when
required, and parent ownership for QObjects. Use a context object for deferred
Qt functors, member-pointer connections and explicit lambda captures. Use
ordinary methods as handlers and Qt slots where meta-object discovery requires
them. Avoid emitting signals during destruction.

Pass a stored callback by value and move it into its owner. Pass a synchronously
invoked callback by const reference. A captured reference must outlive the
lambda. Capture deferred data by value or move. Guard a same-thread QObject
of uncertain lifetime with QPointer. Across threads, deliver work through the
owner's event loop.

Use workers in the bounded scheduler for searches. Keep mutexes with the data
they protect and lock through RAII. Release locks before invoking callbacks or
emitting signals. Copy shared container elements before unlocking. Use const
iteration over shared Qt containers to avoid detaching and reserve capacity
once when a useful size is known.

Write documentation, diagnostics and comments in English. Explain ownership,
thread affinity, side effects or caller obligations where names and types leave
them unclear. Keep cross-module decisions in the [architecture guide](architecture.md).
