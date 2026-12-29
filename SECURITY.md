# Sightline Security Policy & Threat Model

Security is Sightline's first priority. Every filesystem, IPC, parsing, and verification path is designed to fail closed under untrusted repository contents and untrusted local callers.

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
| Contract findings per file | `256` (fail-closed `TooManyFindings`) |
| Daemon frame header / payload | `64 KiB` default (`1 MiB` hard cap), validated before allocation |
| Telemetry payload / batch | `64 KiB` / `64` metrics |
| Socket path length | `104` bytes (`sockaddr_un.sun_path` safe across macOS & Linux) |

### 3. Hardened Unix Domain Socket Daemon

- Rejects relative paths, trailing slashes, `..` segments, control characters, and paths over `104` bytes.
- Requires the parent directory to be a non-symlink directory with exact owner-only mode `0700` (rejects `0`, group/other, and special bits).
- Rejects pre-existing sockets and symlinks at the target path (no blind unlinking or clobbering).
- Binds atomically with mode `0600` using `std.sys.Unix.listen_with_mode`.
- Enforces kernel peer UID authentication (`SO_PEERCRED` / `getpeereid`) against the server's effective UID on every accepted connection.
- Contains per-connection I/O errors (`EPIPE`, `ECONNRESET`) without crashing the accept loop; stops cleanly after `16` consecutive transient accept errors.

### 4. Zero Shell Execution

Sightline invokes zero shell commands, zero external parsers, and zero subprocesses across indexing, analysis, contract verification, daemon serving, MCP serving, and telemetry emission.

### 5. MCP Server Hardening

- Uses first-party `mcp`, `mcp.stdio`, and `jsonrpc` with strict `deny_unknown_fields` argument decoding and bounded message sizes.
- Never writes diagnostics or banners to stdout/stderr during MCP operation.
- Returns JSON-RPC `-32602` on malformed parameters and structured tool errors on operational failures.

### 6. Secret-Taint Verification

- `sightline contract` detects recognised credential prefixes and sensitive identifier assignments across Blood, Rust, Go, TypeScript/JS, and Python.
- Comments, character literals, Rust lifetimes, raw strings, and Python triple-quoted strings are handled explicitly to reduce false positives and prevent bypasses via prefix/ternary tricks.
- Synthetic fixture heuristics suppress obvious test placeholders only inside recognised test files; production literals and recognised prefixes always fail closed.

### 7. Optional Telemetry Safety

- Disabled cleanly with `--no-telltale`; never falls back to relative cwd paths.
- Enforces strict `sightline_*` lowercase ASCII names, bounded labels, and `0700` parent directory validation before dispatch.
- Silently ignores telemetry errors so observability outages never block or crash CLI/MCP workflows.

## Known Platform & Toolchain Limitations (Blood `0.0.26`)

- **Parent directory UID check:** `std.sys.Fs.lstat` exposes `kind` and `mode` only (not `st_uid`). Sightline enforces strict non-symlink `0700` mode checks and relies on `std.sys.Unix.listen_with_mode` and kernel peer UID checks rather than shelling out to `/usr/bin/stat`.
- **Non-blocking UDS client connect:** Blood `0.0.26` `std.sys.Unix.connect(path)` exposes no non-blocking connect flag (`SOCK_NONBLOCK`). The pure `BoundedUnixTransport` unit-test stub intentionally fails closed with `TransportUnavailable` without performing socket I/O. Production CLI telemetry in `src/telemetry/telltale_uds.blood` calls `std.sys.Unix.connect(socket_path)` and immediately enables `std.sys.Net.set_nonblocking(fd, true)`, bounding all subsequent writes and reads with `std.sys.Poll` under a monotonic deadline.

## Reporting Vulnerabilities

If you discover a security issue in Sightline, please report it responsibly through the repository's private security advisory channel rather than opening a public issue with exploit details. Include reproduction steps, affected subcommand or module, and platform/toolchain version.
