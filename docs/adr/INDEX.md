# Architecture Decision Records (ADR) — Index

Concise index of landed architectural decisions for Sightline (`sightline 0.1.0`, Blood `0.0.26`). Entries are anchored directly to source modules and enforced rules rather than speculative proposals.

| ID | Status | Title | Primary Modules |
| --- | --- | --- | --- |
| ADR-0001 | Accepted | Pure Blood `0.0.26` polyglot engine with strict `bandage.toml` layering | `package.blood`, `bandage.toml` |
| ADR-0002 | Accepted | Immutable canonical symbol-graph IR and hard DoS bounds | `src/model/graph.blood` |
| ADR-0003 | Accepted | Content-hashed incremental `bsqlite` WAL index | `src/index/store.blood` |
| ADR-0004 | Accepted | Byte-budgeted Signature Capsules via canonical serialiser | `src/analysis/capsule.blood` |
| ADR-0005 | Accepted | Hardened `0700`/`0600` UDS query daemon with `DaemonTransport` seam | `src/server/uds_daemon.blood` |
| ADR-0006 | Accepted | Consolidated 5-verb stdio MCP server on first-party packages | `src/server/mcp_server.blood` |
| ADR-0007 | Accepted | Dual-path Telltale telemetry: pure trait seam and live UDS egress | `src/telemetry/telltale.blood`, `src/telemetry/telltale_uds.blood` |
| ADR-0008 | Accepted | Zero-sleep deterministic unit testing with virtualised capabilities | `src/*/*_tests.blood`, `src/*_tests.blood` |
| ADR-0009 | Accepted | Zero shell execution and `Unix.connect` + `set_nonblocking` idiom | `src/telemetry/telltale_uds.blood`, `src/server/uds_daemon.blood` |

## Summaries

### ADR-0001 — Pure Blood `0.0.26` Polyglot Engine & Layering
- **Decision:** Build Sightline in pure Blood `0.0.26` supporting Blood, Rust, Go, TypeScript/JS, and Python with zero external runtimes, enforcing downward-only dependencies (`main -> server -> telemetry -> analysis -> index -> parser -> model`) in `bandage.toml`.
- **Consequences:** Single native binary (~3.39 MB with `--opt z --lto full`), explicit `needs { ... }` effect tracking, and compile-time rejection of upward layer imports.

### ADR-0002 — Immutable Canonical Symbol-Graph IR
- **Decision:** Normalise relative paths, sort/deduplicate effects, validate UTF-8/control characters, and sort all IR collections canonically in `sightline.model` with hard caps (`50,000` files, `16 MiB` file, `500,000` symbols, `1,000,000` edges, `64 MiB` JSON).
- **Consequences:** Identical downstream analysis and byte-deterministic JSON across every supported language.

### ADR-0003 — Content-Hashed Incremental `bsqlite` WAL Index
- **Decision:** Cache per-file `FileIndex` JSON keyed by SHA-256 digest in first-party `bsqlite` (WAL mode, `busy_timeout = 5000 ms`, atomic transactions).
- **Consequences:** Unchanged files hit cache directly; modified files are re-parsed and deleted files are pruned cleanly.

### ADR-0004 — Byte-Budgeted Signature Capsules
- **Decision:** Measure capsule UTF-8 size through the single canonical `serialise_capsule` encoder (`DEFAULT_CAPSULE_BUDGET_BYTES = 2047`, `MAX_CAPSULE_BUDGET_BYTES = 65,536`), deduplicating candidates in `O(N log N)` via `std.BTreeMap`.
- **Consequences:** `serialised_bytes` always equals the emitted JSON byte length verbatim, avoiding under-budget overflows or fixed scratch-buffer mismatches.

### ADR-0005 — Hardened `0700`/`0600` UDS Query Daemon
- **Decision:** Serve read-only graph queries (`ping`, `stats`, `find_symbol`) over a `0600` Unix domain socket inside a strict `0700` non-symlink parent directory, authenticated per connection with kernel peer UID (`SO_PEERCRED` / `getpeereid`), behind the `DaemonTransport` capability service.
- **Consequences:** Production uses `LiveDaemonTransport`; tests inject scripted `MockDaemonTransport` layers to exercise `EPIPE`/`ECONNRESET`, auth failures, and oversized headers deterministically.

### ADR-0006 — Consolidated 5-Verb Stdio MCP Server
- **Decision:** Expose five explicit tools (`sightline_index`, `sightline_closure`, `sightline_capsule`, `sightline_tests`, `sightline_contract`) built on first-party `mcp`, `mcp.stdio`, and `jsonrpc` rather than many fragmented verbs or a hand-rolled JSON-RPC parser.
- **Consequences:** Smaller tool surface for LLM agents, strict `deny_unknown_fields` decoding, monotonic `std.sys.Clock.now()` latency metrics, and zero stderr chatter.

### ADR-0007 — Dual-Path Optional Telltale Telemetry
- **Decision:** Keep the pure `TelltaleTransport` trait seam and `BoundedUnixTransport` fail-closed stub in `src/telemetry/telltale.blood` (JSON `application/json` batch framing) while placing the live non-blocking form-encoded UDS sender (`POST /v1/ingest`, `application/x-www-form-urlencoded`) in `src/telemetry/telltale_uds.blood`, invoked by CLI commands `index`, `capsule`, and `contract`.
- **Consequences:** Unit tests remain pure and deterministic while CLI invocations emit real `sightline_*` metrics to Telltale. `serve_mcp_stdio_default` currently injects `BoundedUnixTransport`; switching MCP to live egress is deferred until `McpServer` adopts the live effect set cleanly.

### ADR-0008 — Zero-Sleep Deterministic Unit Testing
- **Decision:** Prohibit wall-clock sleeps and elapsed-duration assertions across unit tests; inject `std.sys.Stdio.Capture`, `std.sys.Clock.Test`, `std.sys.MemFs`, mock `DaemonTransport`, and mock `TelltaleTransport`, using `std.r#test.TempDir` for filesystem/UDS integration checks.
- **Consequences:** Fast, flake-free test runs enforced across CI and local `blood test`.

### ADR-0009 — Zero Shell Execution & Blood `0.0.26` UDS Client Pattern
- **Decision:** Never invoke shell commands or external tools (e.g. `/usr/bin/stat`). Because Blood `0.0.26` `std.sys.Unix.connect(path)` exposes no `SOCK_NONBLOCK` flag, call `std.sys.Unix.connect(socket_path)` followed immediately by `std.sys.Net.set_nonblocking(fd, true)` and `std.sys.Poll`-bounded write/read/close under a monotonic deadline.
- **Consequences:** Preserves zero-subprocess posture and bounds all post-connect socket I/O; residual blocking risk during `connect()` is recorded in [docs/THREAT_MODEL.md](../THREAT_MODEL.md).

## Related Documentation

- [ARCHITECTURE.md](../../ARCHITECTURE.md)
- [SECURITY.md](../../SECURITY.md)
- [docs/THREAT_MODEL.md](../THREAT_MODEL.md)
- [docs/sdr/INDEX.md](../sdr/INDEX.md)
