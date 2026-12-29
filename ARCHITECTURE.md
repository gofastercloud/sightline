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
- Enforces hard denial-of-service bounds (`MAX_FILES_PER_REPO = 50,000`, `MAX_FILE_BYTES = 16 MiB`, `MAX_SYMBOLS_PER_FILE = 10,000`, `MAX_TOTAL_SYMBOLS = 500,000`, `MAX_TOTAL_EDGES = 1,000,000`, `MAX_JSON_BYTES = 64 MiB`).

### 2. Bounded Polyglot Extractors (`src/parser/`)

- `blood.blood` — comment/string-aware Blood `0.0.26` parser extracting namespaces, visibility, algebraic `needs`/`fails` effects, declarations, `test "..."` blocks, imports, and call sites.
- `polyglot_systems.blood` — Rust and Go extractors handling visibility, types/traits/interfaces, imports, calls, `#[test]`, and `func Test*`.
- `polyglot_script.blood` — TypeScript/JavaScript and Python extractors handling comments, template/triple-quoted strings, docstrings, exports/imports, calls, `describe`/`it`/`test`, and `def test_*`.
- All parsers construct canonical `FileIndex` values through `sightline.model`, guaranteeing identical IR invariants across every language.

### 3. Content-Hashed Incremental Index (`src/index/store.blood`)

- Walks supported source files beneath a canonicalised `repo_root`, skipping `.git`, `node_modules`, `target`, `__pycache__`, and `.sightline`.
- Rejects symlinks, traversal segments, non-regular files, excessive directory depth (`DEFAULT_MAX_DIR_DEPTH = 64`), and oversized files.
- Computes SHA-256 digests and persists per-file `FileIndex` JSON rows in `bsqlite` (WAL mode, `busy_timeout = 5000 ms`, atomic `BEGIN IMMEDIATE` / `COMMIT` / `ROLLBACK` batches).
- Only modified or newly added files are re-parsed; deleted files are pruned from `file_cache`.

### 4. Analysis & Verification (`src/analysis/`)

- `closure.blood` — builds `O((F + E) log F)` reverse import and reverse call adjacency maps via `std.BTreeMap`, runs BFS from normalised seed paths to compute shortest-hop `ImpactClosure`, and selects affected test files and symbols (`select_affected_tests`).
- `capsule.blood` — builds deterministic, byte-budgeted `SignatureCapsule` payloads (`DEFAULT_CAPSULE_BUDGET_BYTES = 2047`). Owned files are prioritised ahead of impacted files ordered by `(distance, path)`. Exact UTF-8 wire size is measured using the canonical `serialise_capsule` encoder in a fixed-point loop so `serialised_bytes` matches the emitted JSON verbatim.
- `contract.blood` — evaluates `ChangeContract` across before/after graphs and optional source snapshots:
  - Per-function algebraic effect monotonicity (`needs` and `fails`).
  - Public/exported symbol surface diffing (added, removed, narrowed, widened, signature/field changes).
  - Test monotonicity (removed tests and dropped assertion counts).
  - Comment-, string-, raw-string-, and lifetime-aware secret taint scanning that separates production literals from synthetic test fixtures while failing closed at `MAX_FINDINGS_PER_FILE = 256`.

### 5. Optional Telemetry (`src/telemetry/telltale.blood`, `src/telemetry/telltale_uds.blood`)

- Resolves configuration with precedence `--no-telltale` > `--telltale-uds` > `TELLTALE_UDS` > `$XDG_RUNTIME_DIR/telltale.sock`.
- Enforces the `sightline_` metric namespace, label validation, payload caps (`64 KiB`), and `0700` parent directory checks.
- Isolates socket I/O behind the `TelltaleTransport` trait so tests inject deterministic spies, while `telltale_uds.blood` handles live production CLI emission over UDS (`std.sys.Unix.connect` followed by `set_nonblocking(fd, true)` and `std.sys.Poll`-bounded write/read/close) and degrades silently when unavailable.

### 6. Local Servers (`src/server/`)

- `uds_daemon.blood` — hardened Unix domain socket daemon serving length-prefixed JSON requests (`ping`, `stats`, `find_symbol`) with `0700` parent directory verification, atomic `0600` socket creation, kernel peer UID authentication, bounded frame headers validated prior to payload allocation, and per-connection error containment.
- `mcp_server.blood` — consolidated 5-verb stdio MCP server built on the first-party `mcp`, `mcp.stdio`, and `jsonrpc` packages (`sightline_index`, `sightline_closure`, `sightline_capsule`, `sightline_tests`, `sightline_contract`). Records real monotonic elapsed milliseconds via `std.sys.Clock.now()` and never writes extraneous stderr output.

### 7. CLI Entrypoint (`src/main.blood`)

- Parses global telemetry flags (`--telltale-uds`, `--no-telltale`) and dispatches `index`, `query`, `closure`, `capsule`, `tests`, `contract`, `daemon`, `mcp`, and `doctor` to the layered library modules.
- Emits deterministic JSON to stdout and concise error diagnostics to stderr with fail-closed exit codes (`0` success, `1` runtime/contract failure, `2` CLI usage error).

## First-Party Dependencies

Declared in `package.blood` (Blood `0.0.26`): `bsqlite`, `mcp`, `mcp.stdio`, `jsonrpc`, `yaml`, `cache`, `log`, and test-only `verify`.

## Deterministic Testing

All unit and integration tests avoid wall-clock sleeps and elapsed-duration assertions, using virtualised layers (`std.sys.Stdio.Capture`, `std.sys.Clock.Test`, `std.sys.MemFs`, mock `DaemonTransport`, mock `TelltaleTransport`) and temporary directories (`std.r#test.TempDir`).
