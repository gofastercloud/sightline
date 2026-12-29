# Sightline Architecture

Sightline is a pure Blood (`0.0.26`) polyglot AST symbol-graph and change-contract engine designed around strict layering, immutable canonical data structures, deterministic output, and fail-closed security boundaries.

## Layer Ordering

Enforced by `bandage.toml`:

```mermaid
flowchart TD
    Main["sightline (src/main.blood)"] --> Server["sightline.server (uds_daemon, mcp_server)"]
    Main --> Telemetry["sightline.telemetry (telltale, telltale_uds)"]
    Main --> Analysis["sightline.analysis (closure, capsule, contract)"]
    Main --> Index["sightline.index (store)"]
    Server --> Telemetry
    Server --> Analysis
    Server --> Index
    Server --> Model["sightline.model (graph)"]
    Analysis --> Model
    Index --> Parser["sightline.parser (blood, polyglot_systems, polyglot_script)"]
    Index --> Model
    Parser --> Model
```

Every dependency points strictly downward. No lower layer imports a higher layer, and all OS side effects are explicitly typed in Blood `needs { ... }` effect sets.

## Module Responsibilities

### 1. Immutable Symbol-Graph IR (`src/model/graph.blood`)

- Defines `Language` (`Blood`, `Rust`, `Go`, `TypeScript`, `Python`), `SymbolKind`, `Visibility`, `SymbolId`, `EffectSet`, `SymbolNode`, `ImportEdge`, `CallEdge`, `FileIndex`, and `RepoGraph`.
- Normalises relative paths, sorts and deduplicates effect lists, validates strict UTF-8/control-character rules, enforces symbol-id uniqueness, and sorts every collection canonically before serialisation.
- Enforces hard denial-of-service bounds (`MAX_FILES_PER_REPO = 50,000`, `MAX_FILE_BYTES = 16 MiB`, `MAX_SYMBOLS_PER_FILE = 10,000`, `MAX_IMPORTS_PER_FILE = 2,000`, `MAX_CALLS_PER_FILE = 20,000`, `MAX_TOTAL_SYMBOLS = 500,000`, `MAX_TOTAL_EDGES = 1,000,000`, `MAX_JSON_BYTES = 64 MiB`).

### 2. Bounded Polyglot Extractors (`src/parser/`)

- `blood.blood` — comment/string-aware Blood `0.0.26` parser extracting namespaces, visibility, algebraic `needs`/`fails` effects, declarations, `test "..."` blocks, imports, and call sites.
- `polyglot_systems.blood` — Rust and Go extractors handling visibility, types/traits/interfaces, imports, calls, `#[test]`, and `func Test*`.
- `polyglot_script.blood` — TypeScript/JavaScript and Python extractors handling comments, template/triple-quoted strings, docstrings, exports/imports, calls, `describe`/`it`/`test`, and `def test_*`.
- All parsers construct canonical `FileIndex` values through `sightline.model`, guaranteeing identical IR invariants across every language.

### 3. Content-Hashed Incremental Index (`src/index/store.blood`)

- Walks supported source files beneath a canonicalised `repo_root`, skipping `.git`, `node_modules`, `target`, `__pycache__`, and `.sightline`.
- Rejects symlinks, traversal segments, non-regular files, excessive directory depth (`DEFAULT_MAX_DIR_DEPTH = 64`), excessive entries (`MAX_DIR_ENTRIES = 100,000`), and oversized files.
- Computes SHA-256 digests and persists per-file `FileIndex` JSON rows in `bsqlite` (WAL mode, `busy_timeout = 5000 ms`, atomic `BEGIN IMMEDIATE` / `COMMIT` / `ROLLBACK` batches).
- Only modified or newly added files are re-parsed; deleted files are pruned from `file_cache`.

### 4. Analysis & Verification (`src/analysis/`)

- `closure.blood` — builds `O((F + E) log F)` reverse import and reverse call adjacency maps via `std.BTreeMap`, runs BFS from normalised seed paths to compute shortest-hop `ImpactClosure`, and selects affected test files and symbols (`select_affected_tests`).
- `capsule.blood` — builds deterministic, byte-budgeted `SignatureCapsule` payloads (`DEFAULT_CAPSULE_BUDGET_BYTES = 2047`, `MAX_CAPSULE_BUDGET_BYTES = 65,536`). Owned files are prioritised ahead of impacted files ordered by `(distance, path)`. Exact UTF-8 wire size is measured using the canonical `serialise_capsule` encoder so `serialised_bytes` matches the emitted JSON verbatim.
- `contract.blood` — evaluates `ChangeContract` across before/after graphs and optional source snapshots (`MAX_CONTRACT_SOURCES = 4,096`):
  - Per-function algebraic effect monotonicity (`needs` and `fails`).
  - Public/exported symbol surface diffing (added, removed, narrowed, widened, signature/field changes).
  - Test monotonicity (removed tests and dropped assertion counts).
  - Comment-, string-, raw-string-, and lifetime-aware secret taint scanning that separates production literals from synthetic test fixtures while failing closed at `MAX_FINDINGS_PER_FILE = 256`.

### 5. Optional Telemetry (`src/telemetry/telltale.blood`, `src/telemetry/telltale_uds.blood`)

- Resolves configuration with precedence `--no-telltale` > `--telltale-uds` > `TELLTALE_UDS` > `$XDG_RUNTIME_DIR/telltale.sock`. Parsing stops at `--`, and relative working-directory fallbacks are never used.
- Enforces the `sightline_` lowercase ASCII namespace across six canonical metrics:
  - `sightline_index_ms` (`HistogramMs`)
  - `sightline_files_indexed` (`Gauge`)
  - `sightline_symbols_total` (`Gauge`)
  - `sightline_capsule_bytes` (`HistogramMs`)
  - `sightline_contract_ms` (`HistogramMs`)
  - `sightline_contract_violations_total` (`Counter`)
- Applies strict bounds: `MAX_SOCKET_PATH_BYTES = 104`, `DEFAULT_TIMEOUT_MS = 100`, `MAX_TIMEOUT_MS = 5,000`, `MAX_PAYLOAD_BYTES = 65,536`, `MAX_REQUEST_BYTES = 66,560`, `MAX_METRICS_PER_BATCH = 64`, `MAX_METRIC_NAME_BYTES = 96`, `MAX_LABELS_PER_METRIC = 8`, `MAX_LABEL_BYTES = 128`, and `MAX_RESPONSE_BYTES = 4,096`.
- Uses two deliberately separated emission paths:
  - **Live CLI UDS egress (`telltale_uds.blood`):** `emit_sightline_metrics` delegates to `emit_sightline_metrics_live`, which checks `check_uds_parent_0700` (non-symlink `0700` parent directory and non-symlink socket entry) and sends each valid metric as a form-encoded HTTP/1.1 `POST /v1/ingest` (`Content-Type: application/x-www-form-urlencoded`, body `name=<metric>&value=<num>&kind=gauge|counter`, mapping `HistogramMs` and `Gauge` to `gauge`). `send_uds_request` calls `std.sys.Unix.connect(socket_path)`, immediately enables `std.sys.Net.set_nonblocking(fd, true)`, drives writes and reads via `std.sys.Poll` under a monotonic `std.sys.Clock.now()` deadline, closes `fd` with `defer`, returns `.Sent` on `2xx` and `.Rejected` on `4xx`/`5xx`, and degrades silently on any error.
  - **Pure trait seam (`telltale.blood`):** `TelltaleTransport` decouples JSON framing (`application/json` via `serialise_metrics_json`), policy checks, and `emit_batch` / `emit_batch_checked` from socket I/O so unit tests inject deterministic spies. `BoundedUnixTransport` is a pure fail-closed stub that returns `.TransportUnavailable` without opening a socket.

### 6. Local Servers (`src/server/`)

- **Hardened `0700` UDS query daemon (`uds_daemon.blood`):**
  - Verifies `socket_path` via `verify_parent_dir_0700` (absolute POSIX path, `<= 104` bytes, no trailing `/`, no `..`, no control/NUL bytes, non-symlink `.Dir` parent with strict `(mode & 0o7777) == 0o700` permissions) and `verify_socket_path_unbound` (rejects pre-existing sockets and symlinks without unlinking).
  - Detects the daemon's effective UID via `detect_current_uid` (transient `std.sys.Unix.pair()` + `std.sys.Unix.peer` + `std.os.UnixPeer.uid`) and binds atomically with mode `0600` using `std.sys.Unix.listen_with_mode` (`DEFAULT_BACKLOG = 128`).
  - Isolates accept, peer credential lookup, bounded receive, send, and close behind the `DaemonTransport` capability service (`LiveDaemonTransport` for production; scripted mocks for tests).
  - Authenticates every accepted connection against `expected_uid` using kernel peer credentials (`SO_PEERCRED` / `getpeereid` via `std.sys.Unix.peer`).
  - Reads 4-byte big-endian length-prefixed frames (`DEFAULT_MAX_FRAME_BYTES = 65,536`, `HARD_MAX_FRAME_BYTES = 1,048,576`), validating the header length before allocating the payload buffer.
  - Serves read-only `GraphQueryHandler` operations (`ping`, `stats`, `find_symbol`, capped at `MAX_MATCH_RESULTS = 64`).
  - Contains per-connection I/O errors (`EPIPE`, `ECONNRESET`, frame faults, peer auth failures) in `DaemonStats` without crashing the accept loop, exiting cleanly after `DEFAULT_MAX_CONSECUTIVE_ACCEPT_ERRORS = 16` consecutive transient accept errors.
- **Consolidated 5-verb stdio MCP server (`mcp_server.blood`):**
  - Built on the first-party `mcp`, `mcp.stdio`, and `jsonrpc` packages with newline-delimited JSON-RPC over stdio and zero shell execution.
  - Exposes exactly five tools: `sightline_index` (read-write; caches `active_graph` for the session), `sightline_closure`, `sightline_capsule`, `sightline_tests`, and `sightline_contract` (all four read-only).
  - Enforces `@std.Json(deny_unknown_fields)` decoding, `additionalProperties: false` JSON schemas, MCP tool annotations (`destructive_hint: false`, `idempotent_hint: true`, `open_world_hint: false`), and bounded message sizes (`HARD_MCP_MAX_MESSAGE_BYTES = 16,777,216`).
  - Measures tool latencies using monotonic `std.sys.Clock.now()` deltas (`monotonic_elapsed_ms`), returns JSON-RPC `-32602` on malformed parameters and structured tool errors on operational failures, and never writes extraneous stderr output.
  - Note: `serve_mcp_stdio_default` currently passes the pure `BoundedUnixTransport` stub to `serve_mcp_stdio` (emitting via `emit_batch_checked` JSON framing). Live UDS egress is currently active on the CLI path (`cmd_index`, `cmd_capsule`, `cmd_contract`).

### 7. CLI Entrypoint (`src/main.blood`)

- Parses global telemetry flags (`--telltale-uds`, `--no-telltale`) and dispatches `index`, `query`, `closure`, `capsule`, `tests`, `contract`, `daemon`, `mcp`, and `doctor` to the layered library modules.
- Declares tight per-command effect sets: `cmd_index`, `cmd_capsule`, and `cmd_contract` carry `{ std.sys.Fs, std.sys.Clock, std.sys.Stdio, std.sys.Unix, std.sys.Net, std.sys.Poll }` for live Telltale egress; `cmd_daemon` carries `{ std.sys.Fs, std.sys.Stdio, std.sys.Unix, std.sys.Net }`; `cmd_mcp` carries `{ std.sys.Fs, std.sys.Clock, std.sys.Stdio }`.
- Emits deterministic JSON to stdout and concise error diagnostics to stderr with fail-closed exit codes (`0` success, `1` runtime/contract failure, `2` CLI usage error).

## First-Party Dependencies

Declared in `package.blood` (Blood `0.0.26`): `bsqlite`, `mcp`, `mcp.stdio`, `jsonrpc`, `yaml`, `cache`, `log`, and test-only `verify`.

## Deterministic Testing

All unit and integration tests avoid wall-clock sleeps and elapsed-duration assertions, using virtualised layers (`std.sys.Stdio.Capture`, `std.sys.Clock.Test`, `std.sys.MemFs`, mock `DaemonTransport`, mock `TelltaleTransport`) and temporary directories (`std.r#test.TempDir`). `src/legacy_name_audit_tests.blood` guards docs, skill, config, and sources against residual legacy identifiers.

## Related Documentation

- [SECURITY.md](SECURITY.md) — security guarantees, bounds, and Blood `0.0.26` platform constraints
- [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md) — trust boundaries, STRIDE threat matrix, and residual risks
- [docs/adr/INDEX.md](docs/adr/INDEX.md) — architecture decision records index
- [docs/sdr/INDEX.md](docs/sdr/INDEX.md) — security decision records index
