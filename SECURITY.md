# Sightline Security Policy & Threat Model

Security is Sightline's first priority. Every filesystem, IPC, parsing, and verification path is designed to fail closed under untrusted repository contents and untrusted local callers. For trust boundaries, STRIDE analysis, and residual risk tracking, see [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md).

## Security Guarantees

### 1. Repository-Root Confinement & Symlink TOCTOU Defence

- `repo_root` is canonicalised via `std.sys.Fs.resolve` and verified to be a directory before walking.
- Every repo-relative path rejects absolute paths, backslashes, `..` traversal segments, NUL bytes, and ASCII control characters.
- Directory walks use `lstat`, skip symlinks, and confirm each subdirectory resolves strictly beneath `canon_root`.
- Confined reads (`src/index/store.blood`) validate every intermediate directory prefix via `lstat`, open the leaf with `O_NOFOLLOW | O_NONBLOCK` (`.ReadNonBlockNoFollow`), inspect the opened descriptor with `stat_fd`, re-check intermediate directories, re-resolve `realpath`, and verify `(dev, inode)` equality before reading a single byte.
- Reads stop immediately if observed bytes exceed `max_file_bytes` (even when a file grows after `fstat`).

### 2. Denial-of-Service & Memory Bounds

Hard caps are enforced across every stage:

| Boundary | Limit |
| --- | --- |
| Files per repository | `50,000` |
| Directory walk depth | `64` |
| Directory entries scanned | `100,000` |
| Single source file size | `16 MiB` |
| Symbols per file / total | `10,000` / `500,000` |
| Imports / calls per file | `2,000` / `20,000` |
| Total edges | `1,000,000` |
| Serialised `RepoGraph` JSON | `64 MiB` |
| Default Signature Capsule | `2,047` bytes (`64 KiB` hard cap) |
| Contract sources / findings per file | `4,096` / `256` (fail-closed `TooManyFindings`) |
| Daemon frame header / payload | `64 KiB` default (`1 MiB` hard cap), validated before allocation |
| Daemon query matches / consecutive accept errors | `64` matches / `16` transient errors |
| MCP stdio message size | `mcp.DEFAULT_MAX_MESSAGE_BYTES` (`16 MiB` hard cap) |
| Telemetry payload / request / response | `64 KiB` / `66,560` bytes / `4,096` bytes |
| Telemetry batch / timeout | `64` metrics / `100 ms` default (`5,000 ms` hard cap) |
| Telemetry metric name / labels | `96` bytes / `8` labels × `128` bytes |
| Socket path length | `104` bytes (`sockaddr_un.sun_path` safe across macOS & Linux) |

### 3. Hardened `0700` Unix Domain Socket Daemon (`src/server/uds_daemon.blood`)

- Rejects relative paths, trailing slashes, `..` segments, control/NUL characters, and paths over `104` bytes via `sightline.telemetry.validate_socket_path`.
- Requires the parent directory to be a non-symlink directory with exact owner-only mode `0700` via `is_strict_dir_mode_0700` (`mode != 0 && (mode & 0o7777) == 0o700`), rejecting `0`, group/other bits, and special bits (setuid, setgid, sticky).
- Rejects pre-existing sockets and symlinks at the target path via `verify_socket_path_unbound` (no blind unlinking or clobbering).
- Detects the daemon's effective UID via `detect_current_uid` (transient `std.sys.Unix.pair()` + kernel peer credentials) and binds atomically with mode `0600` using `std.sys.Unix.listen_with_mode` (`DEFAULT_BACKLOG = 128`).
- Enforces kernel peer UID authentication (`SO_PEERCRED` / `getpeereid` via `std.sys.Unix.peer` and `std.os.UnixPeer.uid`) against `cfg.expected_uid` on every accepted connection. Mismatches fail closed with `.UnauthorisedPeer`, close the socket, and increment `DaemonStats.auth_rejected`.
- Validates 4-byte big-endian length-prefixed frame headers before allocating payload buffers (`EmptyFrame` and `FrameTooLarge` increment `DaemonStats.frame_rejected`).
- Contains per-connection I/O errors (`EPIPE`, `ECONNRESET`, short reads, malformed JSON) without crashing the accept loop; stops cleanly after `16` consecutive transient accept errors (`WouldBlock`, `TimedOut`, `BrokenPipe`, `ECONNRESET`, `EPIPE`).
- Exposes read-only operations only (`ping`, `stats`, `find_symbol` capped at `64` hits).

### 4. Zero Shell Execution

Sightline invokes zero shell commands, zero external parsers, and zero subprocesses across indexing, analysis, contract verification, daemon serving, MCP serving, and telemetry emission.

### 5. Consolidated 5-Verb MCP Stdio Server Hardening (`src/server/mcp_server.blood`)

- Built on first-party `mcp`, `mcp.stdio`, and `jsonrpc` with strict `@std.Json(deny_unknown_fields)` argument decoding, `additionalProperties: false` schemas, and bounded message sizes (`HARD_MCP_MAX_MESSAGE_BYTES = 16 MiB`).
- Restricts the attack surface to five explicit tools: `sightline_index` (read-write) and four read-only tools (`sightline_closure`, `sightline_capsule`, `sightline_tests`, `sightline_contract`). All tools declare `destructive_hint: false`, `idempotent_hint: true`, and `open_world_hint: false`.
- Never writes diagnostics, logs, or banners to stdout or stderr during MCP operation, preventing protocol corruption and accidental leakage.
- Returns JSON-RPC `-32602` (`ERR_INVALID_PARAMS`) on malformed or unknown parameters and structured tool errors on operational failures (e.g. `no_graph_loaded`, `index_failed`, `contract_failed`).
- Reuses `sightline.index.index_repo` confinement limits when handling `sightline_index`.

### 6. Secret-Taint Verification (`src/analysis/contract.blood`)

- `sightline contract` detects recognised credential prefixes and sensitive identifier assignments across Blood, Rust, Go, TypeScript/JS, and Python.
- Comments, character literals, Rust lifetimes, raw strings, ternary/case colons, and Python triple-quoted strings are handled explicitly to reduce false positives and prevent bypasses.
- Synthetic fixture heuristics suppress obvious test placeholders only inside recognised test files and never suppress recognised credential prefixes.
- Fails closed with `TooManyFindings` once per-file findings reach `MAX_FINDINGS_PER_FILE = 256`.

### 7. Optional Telemetry & Live Telltale UDS Egress (`src/telemetry/`)

- Disabled cleanly with `--no-telltale`; never falls back to relative working-directory paths. Precedence: `--no-telltale` > `--telltale-uds` > `TELLTALE_UDS` > `$XDG_RUNTIME_DIR/telltale.sock` (stops at `--`).
- Validates absolute socket paths (`<= 104` bytes, no trailing `/`, no `..`, no control/NUL chars) and enforces `check_uds_parent_0700` (non-symlink `0700` parent directory and non-symlink socket entry with `s_stat.kind == .Other`) before opening a socket.
- Restricts metric names to lowercase ASCII digits/underscores under `sightline_*` (`<= 96` bytes) and drops invalid or excess labels (preventing CRLF, JSON, and form-parameter injection).
- **Live CLI egress (`src/telemetry/telltale_uds.blood`):** `emit_sightline_metrics` delegates to `emit_sightline_metrics_live`, sending one bounded form-encoded HTTP/1.1 `POST /v1/ingest` per valid metric (`name=<metric>&value=<num>&kind=gauge|counter`, `Content-Type: application/x-www-form-urlencoded`, capped at `MAX_METRICS_PER_BATCH = 64` and `MAX_REQUEST_BYTES = 66,560`). Immediately after `std.sys.Unix.connect(socket_path)`, it calls `std.sys.Net.set_nonblocking(fd, true)`, drives writes and reads via `std.sys.Poll` under a monotonic `std.sys.Clock.now()` deadline (`DEFAULT_TIMEOUT_MS = 100`, `MAX_TIMEOUT_MS = 5,000`), caps response reads at `MAX_RESPONSE_BYTES = 4,096`, closes `fd` via `defer`, and classifies `2xx` as `.Sent` and `4xx`/`5xx` as `.Rejected`.
- Silently ignores all telemetry outcomes on CLI invocations so observability outages, rejections, or insecure endpoints never block, crash, or alter exit codes.
- **MCP telemetry note:** `serve_mcp_stdio_default` currently passes the pure fail-closed `BoundedUnixTransport` stub (which returns `.TransportUnavailable` without socket I/O) into `serve_mcp_stdio`.

## Known Platform & Toolchain Limitations (Blood `0.0.26`)

- **Parent directory UID check:** `std.sys.Fs.lstat` exposes `kind` and `mode` only (not `st_uid`). Sightline enforces strict non-symlink `0700` mode checks and relies on `std.sys.Unix.listen_with_mode` and kernel peer UID checks rather than shelling out to `/usr/bin/stat`.
- **Non-blocking UDS client connect:** Blood `0.0.26` `std.sys.Unix.connect(path)` exposes no non-blocking connect flag (`SOCK_NONBLOCK`). The pure `BoundedUnixTransport` unit-test stub fails closed with `.TransportUnavailable` without performing socket I/O. Production CLI telemetry in `src/telemetry/telltale_uds.blood` calls `std.sys.Unix.connect(socket_path)` and immediately enables `std.sys.Net.set_nonblocking(fd, true)`, bounding all subsequent writes and reads with `std.sys.Poll` under a monotonic deadline.
- **Mode mask asymmetry:** `uds_daemon.blood` checks `(mode & 0o7777u16) == 0o700u16` (rejecting special bits), whereas `telltale.blood` `is_mode_0700` currently checks `(mode & 0o777u16) == 0o700u16`. Tracked as a hardening item in [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md).
- **Socket kind precision:** `check_uds_parent_0700` verifies the target entry via `lstat` as `s_stat.kind == .Other` (non-symlink, non-regular, non-directory) because `std.sys.Fs.lstat` groups Unix sockets under `.Other`.

## Related Documentation

- [ARCHITECTURE.md](ARCHITECTURE.md) — module layering and runtime data flow
- [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md) — STRIDE threat model and residual risks
- [docs/adr/INDEX.md](docs/adr/INDEX.md) — architecture decision records index
- [docs/sdr/INDEX.md](docs/sdr/INDEX.md) — security decision records index

## Reporting Vulnerabilities

If you discover a security issue in Sightline, please report it responsibly through the repository's private security advisory channel rather than opening a public issue with exploit details. Include reproduction steps, affected subcommand or module, and platform/toolchain version.
