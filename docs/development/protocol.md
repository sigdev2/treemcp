# MCP protocol compatibility

TreeMCP targets **2025-11-25** over stdio. Clients launch `treemcp` without a subcommand. Changing the pin requires updating the handshake, wire tests and
this record together. [Published specification](https://modelcontextprotocol.io/specification/2025-11-25)

## Session contract

1. Send `initialize` with a protocol version string, capabilities object and
   client information (name and version). The server returns its build identity,
   the pinned revision and the static `tools` capability. A client proposing a
   different revision receives the pin and should disconnect if it cannot use it.
2. Send `notifications/initialized` before discovering or calling tools. A ping
   is accepted throughout initialization. Initialization can succeed once per process.
3. Use a fresh string or integer ID for every request in the session, including
   failed requests. Notifications have no ID and receive no reply.
4. Close stdin to finish the session. Each direction carries one UTF-8 JSON
   object per LF-terminated record. CLI diagnostics use stderr.

See the official [lifecycle](https://modelcontextprotocol.io/specification/2025-11-25/basic/lifecycle),
[message types](https://modelcontextprotocol.io/specification/2025-11-25/basic)
and [stdio transport](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports).

## Wire limits and errors

| Limit | Behavior |
| --- | --- |
| 1 MiB before LF | Accept LF or CRLF. Discard an oversized record through its delimiter and resume with the next record. The optional CR counts toward the limit. |
| 64 levels below the root, 1,024 members per object | Reject deeper values, wider objects and duplicate member names. |
| 65,536 JSON values per input record, including object keys | Reject larger structures after parsing and before conversion to Qt JSON. The same limit applies to CLI argument objects. |
| Request ID | Accept signed 64-bit integer literals and strings up to 1,024 UTF-8 bytes. Numeric and string IDs are distinct. |
| 16,384 admitted request IDs per process | At capacity, new requests receive `-32001`. Start a new session to continue. |

Malformed UTF-8 or JSON, blank records and an unfinished record at EOF produce
`-32700`. Invalid envelopes, batch arrays and reused IDs produce `-32600`.
TreeMCP echoes an identifiable ID on an invalid envelope and counts it toward
the session limit. A subsequent request using that ID is rejected.
Malformed JSON and an ambiguous top-level ID (such as duplicate `id` members)
produce an error with the field omitted. The pinned MCP schema makes the error
ID optional and types a present ID as a string or integer. Generic JSON-RPC
2.0 specifies `"id": null` for an unknown ID. TreeMCP follows the MCP wire
schema here. [MCP error response](https://modelcontextprotocol.io/specification/2025-11-25/schema#jsonrpcerrorresponse)
and [JSON-RPC response object](https://www.jsonrpc.org/specification#response_object).

Unknown methods receive
`-32601`, malformed parameters receive `-32602`, and tools called before the
handshake completes receive `-32002`. The server issues no client requests.
Unknown notifications and unsolicited well-formed responses are ignored.
For `notifications/cancelled`, `params.requestId` follows the same integer
and string limits as a request ID. Invalid cancellation IDs are ignored.

## Read-only tools

`tools/list` sets `annotations.readOnlyHint` to `true` for `languages`,
`query_validate`, `syntax_tree`, `symbol_search`, `structural_search` and
`batch_search`. This hint applies to every operation and option of each
tool. Keep future searches read-only. The [workspace boundary](security.md)
applies independently of client handling of the hint.

`check_workspace` and `release_workspace` omit the hint because they manage
shared registrations in session memory. Neither changes project files.
An instrumented [test build](search-performance.md#profile-a-test-build)
omits the hint on all tools while recording profiling events.

## Tool errors

When the output or scheduler budget is exhausted, a tool request can
receive `-32001`. Drain pending replies before retrying with a new request ID.
A second batch receives this error before detailed argument validation while
the first is active. The coordinator compiles glob filters after admission.

An unknown tool or malformed call produces a protocol error. An argument that
violates a low-level tool's schema produces a tool result with `isError`.
For `symbol_search`, intent validation and execution return structured
[statuses](../user/tools.md#plan-a-search). Session and workspace ID
errors retain their transport error codes. An invalid
query passed to `query_validate` is a successful validation call with
`valid: false`. Preserve these distinctions when changing dispatch or schemas.
Successful calls expose the same object as `structuredContent` and compact
JSON in text content. [Tool contracts](../user/tools.md)

## Workspace selection

For `symbol_search`, supply `projectRoot` on each MCP request. A live
request resolves the absolute path inside the worker against the startup
directory and workspace mode, then holds the selected directory for
that request only. No registration is created. An out-of-scope root
returns `status: projectMismatch` without reading source. Failed checks
and forbidden traversal return tool errors. A dry run checks request
syntax and produces a plan without resolving a directory. The CLI uses
`--workspace-root` for both `search` and `call` and omits `projectRoot`.

### Custom queries and syntax trees

`tools/list` publishes `check_workspace`, `release_workspace` and the file
argument schemas for the active `--workspace-mode`. The check has a five-second budget from input
arrival. Its result is either `{"matches":true,"workspaceId":"…"}` or
`{"matches":false}`. The session retains up to 64 registered directories.
Repeating a check for the same directory reuses its ID, including at capacity.
A replacement at the same path takes over its slot with a new ID. A late
check that observed the old directory cannot displace the new registration.
On a conflicting identity, only a check that started filesystem resolution
after registration may replace it. Overlapping observations can require a retry.
Capacity, I/O and forbidden traversal failures use tool errors.

`release_workspace` takes `{"workspaceId":"…"}` and returns `{"released":true}`.
It removes the shared ID for the entire session, including all clients of the
same registration. Existing file requests keep their references. Releasing an
unknown or already released ID returns `invalid_workspace_id`. A pending
`check_workspace` can still register the path with a fresh ID.

`project` accepts the startup directory. The ID is optional for custom
queries and syntax trees in this mode. `multi-project` accepts a strict descendant and
requires the ID on file calls. The ID is a top-level field on each call, including
batch, and is invalid with `source`. Inline searches need no registration.
Unknown or stale IDs produce `isError: true` with
`_meta["treemcp/errorCode"] = "invalid_workspace_id"` before source reads.

Each file request retains its chosen directory. Subsequent selection of another
project has no effect on that request. Check the project again after reconnecting.
The one-shot `call` command selects the directory with `--workspace-root`.
