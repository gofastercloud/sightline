# Sightline Threat Model

Status: Active (`sightline 0.1.0`, Blood `0.0.26`).
Companion documents: [SECURITY.md](../SECURITY.md), [ARCHITECTURE.md](../ARCHITECTURE.md), [docs/adr/INDEX.md](adr/INDEX.md), [docs/sdr/INDEX.md](sdr/INDEX.md).

## 1. Scope & Trust Boundaries

Sightline operates entirely locally with zero shell execution, zero external runtimes, and zero outbound network sockets beyond an optional local Unix domain socket (Telltale).

```mermaid
flowchart LR
    Repo["Untrusted Repo Files & Symlinks"] -->|"confined lstat + O_NOFOLLOW"| Engine["Sightline Core (CLI / Index / Analysis)"]
    Peer["Local UDS Peer"] -->|"0700 dir / 0600 sock + SO_PEERCRED"| Daemon["UDS Query Daemon (uds_daemon.blood)"]
    Daemon --> Engine
    McpClient["MCP Stdio Client"] -->|"newline JSON-RPC + deny_unknown_fields"| Mcp["5-Verb MCP Server (mcp_server.blood)"]
    Mcp --> Engine
    Engine -->|"WAL SQLite cache"| Db[("bsqlite Index DB")]
    Engine -.->|"0700 check + non-blocking POST /v1/ingest"| Telltale["Optional Telltale UDS Collector"]
```

Trust boundaries:

1. **TB-1 (Filesystem):** Repository trees, intermediate directories, symlinks, filenames, and source contents are untrusted.
2. **TB-2 (Local UDS Daemon):** Connecting local processes and socket parent directories are untrusted until `0700`/`0600` checks and kernel peer UID verification pass.
3. **TB-3 (MCP Stdio):** JSON-RPC frames and tool arguments from MCP clients are untrusted.
4. **TB-4 (Telltale Egress):** `--telltale-uds`, `TELLTALE_UDS`, `$XDG_RUNTIME_DIR`, the target socket, and collector HTTP responses are untrusted.

## 2. Assets & Security Objectives

- **Host filesystem & credentials:** Never read outside `repo_root`, never follow symlinks, never leak secrets or mutate host paths outside the requested SQLite DB or UDS socket.
- **Integrity of IR & contracts:** Canonical, deterministic `RepoGraph` and fail-closed `ChangeContract` verdicts that cannot be bypassed by parser confusion or finding-cap saturation.
- **Availability:** Bounded memory, bounded I/O, bounded accept-error loops, and zero crashes from hostile peers (`EPIPE`/`ECONNRESET`) or unresponsive telemetry collectors.
- **Non-interference of telemetry:** Optional metrics never block, crash, or alter CLI exit codes.

## 3. STRIDE Threat Matrix

### 3.1 Hardened `0700` UDS Query Daemon (`src/server/uds_daemon.blood`)

| STRIDE | Threat | Control / Mitigation | Verification Anchor |
| --- | --- | --- | --- |
| Spoofing | Another local UID connects to the daemon socket | Atomic `0600` socket creation via `std.sys.Unix.listen_with_mode` + per-connection kernel peer UID check (`SO_PEERCRED` / `getpeereid` via `std.sys.Unix.peer`) against `detect_current_uid()` | `verify_peer_uid`, `check_active_peer`, `server_tests.blood` |
| Spoofing | Attacker pre-creates a symlink or rogue socket at `--socket` | `verify_socket_path_unbound` rejects existing files, sockets (`.SocketExists`), and symlinks (`.SymlinkDenied`) without unlinking; `listen_with_mode` refuses to clobber | `verify_socket_path_unbound`, `bind_daemon_socket` |
| Tampering | Group/world-writable or special-bit parent directory allows socket swap | `verify_parent_dir_0700` requires non-symlink `.Dir` with exact `(mode & 0o7777) == 0o700` (rejects `0`, group/other, setuid/setgid/sticky) | `is_strict_dir_mode_0700`, `server_tests.blood` |
| Tampering | Malformed or unrecognised query mutates graph state | `GraphQueryHandler` is read-only (`ping`, `stats`, `find_symbol`); malformed UTF-8/JSON returns `malformed_request` | `parse_daemon_request`, `GraphQueryHandler` |
| Info Disclosure | Oversized `find_symbol` result leaks excessive graph metadata | Results capped at `MAX_MATCH_RESULTS = 64`; response size capped at `clamp_max_frame_bytes` | `find_symbol_ids`, `encode_error_response` |
| DoS | 4-byte length prefix claims gigabytes to trigger OOM | `read_bounded_frame` decodes header and rejects `0` (`.EmptyFrame`) or `> limit` (`.FrameTooLarge`, default `64 KiB`, hard cap `1 MiB`) *before* allocating payload buffer | `read_bounded_frame`, `decode_frame_header` |
| DoS | Clients trigger `EPIPE` / `ECONNRESET` or transient accept errors to crash daemon | Per-connection fault containment records `DaemonStats` counters and closes the active fd; `serve_daemon` continues and exits cleanly after `16` consecutive transient accept errors | `serve_daemon`, `handle_one_conn`, `server_tests.blood` |
| EoP | Path traversal or control bytes in socket path | `validate_socket_path` enforces absolute POSIX path, `<= 104` bytes, no trailing `/`, no `..`, no control/NUL chars | `validate_socket_path` |

### 3.2 Consolidated 5-Verb Stdio MCP Server (`src/server/mcp_server.blood`)

| STRIDE | Threat | Control / Mitigation | Verification Anchor |
| --- | --- | --- | --- |
| Spoofing | Unknown tool name or spoofed field smuggled in JSON-RPC args | Explicit 5-verb allowlist (`sightline_index`, `sightline_closure`, `sightline_capsule`, `sightline_tests`, `sightline_contract`); `@std.Json(deny_unknown_fields)` and `additionalProperties: false` schemas; `-32602` on invalid params | `build_mcp_catalog`, `dispatch_tool`, `mcp_server_tests.blood` |
| Tampering | Protocol framing injection via stdout/stderr chatter | Uses first-party `mcp`, `mcp.stdio`, and `jsonrpc`; zero banners or diagnostics written to stdout/stderr | `serve_mcp_stdio` |
| Tampering | Destructive operations or external network calls via MCP | Four tools are strictly read-only; all five declare `destructive_hint: false`, `open_world_hint: false`; zero shell execution | `build_tool`, `build_mcp_catalog` |
| Info Disclosure | `sightline_index` escapes `repo_root` via client-supplied path | Delegates directly to `sightline.index.index_repo` with full confinement and `IndexLimits` caps | `handle_index_tool` |
| DoS | Oversized JSON-RPC frame exhausts memory | `clamp_mcp_max_bytes` enforces `mcp.DEFAULT_MAX_MESSAGE_BYTES` default and `HARD_MCP_MAX_MESSAGE_BYTES = 16 MiB` hard cap | `new_mcp_session` |
| Repudiation | Synthetic or zeroed telemetry timing hides slow runs | Latencies computed from monotonic `std.sys.Clock.now()` deltas via `monotonic_elapsed_ms` | `handle_index_tool`, `handle_contract_tool` |

### 3.3 Live Telltale UDS Egress (`src/telemetry/telltale.blood`, `src/telemetry/telltale_uds.blood`)

| STRIDE | Threat | Control / Mitigation | Verification Anchor |
| --- | --- | --- | --- |
| Spoofing | Relative cwd socket hijack or spoofed collector path | `resolve_config` checks `--no-telltale` > `--telltale-uds` > `TELLTALE_UDS` > `$XDG_RUNTIME_DIR/telltale.sock`, stops at `--`, and rejects relative paths, `..`, trailing `/`, control/NUL, and paths `> 104` bytes | `resolve_config`, `validate_socket_path`, `telltale_tests.blood` |
| Tampering | Symlinked socket or group/world-writable runtime dir | `check_uds_parent_0700` checks parent is non-symlink `.Dir` with `0700` permissions and target is non-symlink `.Other` via `lstat` before connecting | `check_uds_parent_0700`, `emit_sightline_metrics_live` |
| Tampering | Metric name or label injects CRLF, HTTP headers, or form params | `is_valid_metric_name` restricts names to `sightline_[a-z0-9_]+` (`<= 96` bytes); labels validated (`<= 8` labels, `<= 128` bytes, no control/NUL); form body contains only validated name, numeric `u64` value, and literal `gauge`/`counter` | `build_form_ingest_body`, `is_valid_metric_name` |
| DoS | Slow or wedged collector stalls CLI commands | `send_uds_request` calls `set_nonblocking(fd, true)` immediately after `Unix.connect`, bounds writes/reads with `std.sys.Poll` under a monotonic deadline (`100 ms` default, `5,000 ms` max), and closes `fd` with `defer` | `send_uds_request`, `wait_fd_ready`, `telltale_tests.blood` |
| DoS | Collector returns huge or malformed HTTP response | Reads capped at `MAX_RESPONSE_BYTES = 4,096`; status parser validates `HTTP/<ver> <3-digit>` strictly; `2xx` -> `.Sent`, `4xx`/`5xx`/other -> `.Rejected` | `read_status_nonblocking`, `parse_http_status_code` |
| Availability | Telemetry failure breaks CLI workflow | `emit_sightline_metrics` discards outcomes silently so outages, rejections, or insecure sockets never fail CLI exit codes | `emit_sightline_metrics` |

### 3.4 Confined Indexing & Contract Verification (Summary)

| Boundary | Key Threat | Control / Mitigation |
| --- | --- | --- |
| `src/index/store.blood` | Symlink traversal / intermediate-directory swap TOCTOU | Prefix `lstat`, leaf `O_NOFOLLOW | O_NONBLOCK`, post-open `stat_fd` + `realpath` `(dev, inode)` match, strict `max_file_bytes` / `max_files` / `max_dir_depth` caps |
| `src/analysis/contract.blood` | Hardcoded secret bypass via comments, lifetimes, ternary colons, or finding-cap flood | Explicit lexer rules for Blood/Rust/Go/TS/Python; recognised prefixes never suppressed by test heuristics; fail-closed `TooManyFindings` at `256` |

## 4. Residual Risks & Blood `0.0.26` Constraints

1. **Parent directory `st_uid` unavailable:** `std.sys.Fs.lstat` exposes `kind` and `mode` only (not `st_uid`). Sightline avoids shelling out to `/usr/bin/stat`, enforcing exact non-symlink `0700` mode checks and relying on kernel peer UID auth (`SO_PEERCRED` / `getpeereid`) and `std.sys.Unix.listen_with_mode`.
2. **Blocking `Unix.connect` handoff window:** Blood `0.0.26` `std.sys.Unix.connect(path)` lacks a `SOCK_NONBLOCK` flag. Under an adversarial listener with a saturated accept backlog, `connect()` itself can block before `std.sys.Net.set_nonblocking(fd, true)` runs; all subsequent writes and reads are non-blocking and `std.sys.Poll`-bounded.
3. **Mode mask asymmetry (`telltale.blood` vs `uds_daemon.blood`):** `uds_daemon.blood` masks `0o7777` (rejecting setuid/setgid/sticky bits), while `telltale.blood` `is_mode_0700` masks `0o777`. Aligning `telltale.blood` to `0o7777` is a straightforward follow-up hardening change.
4. **Socket entry kind granularity:** `check_uds_parent_0700` checks `s_stat.kind == .Other` because `std.sys.Fs.lstat` does not distinguish sockets from FIFOs or device nodes under `.Other`.
5. **MCP telemetry stub:** `serve_mcp_stdio_default` currently injects `BoundedUnixTransport` (fail-closed stub returning `.TransportUnavailable`), so live Telltale UDS egress is active on CLI commands (`index`, `capsule`, `contract`) but not yet on the MCP server loop.
6. **Per-metric live UDS requests:** `emit_sightline_metrics_live` issues one HTTP request per metric (up to `MAX_METRICS_PER_BATCH = 64`), increasing worst-case wall time when a collector stalls near `timeout_ms`.
7. **Session-scoped `active_graph`:** Within a single `sightline mcp` stdio session, `sightline_index` updates `active_graph` used by subsequent calls that omit an explicit `graph` parameter; callers requiring isolation across repositories should run separate MCP sessions or pass `graph` explicitly.
