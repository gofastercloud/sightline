# Security Decision Records (SDR) — Index

Concise index of landed security decisions for Sightline (`sightline 0.1.0`, Blood `0.0.26`). Full STRIDE analysis and residual risks live in [docs/THREAT_MODEL.md](../THREAT_MODEL.md).

| ID | Status | Title | Enforcement Location |
| --- | --- | --- | --- |
| SDR-0001 | Accepted | Repo-root confinement & symlink TOCTOU defence | `src/index/store.blood` |
| SDR-0002 | Accepted | Hard fail-closed DoS bounds across all stages | `model`, `index`, `analysis`, `server`, `telemetry` |
| SDR-0003 | Accepted with Limitation | Strict `0700` parent dir & atomic `0600` UDS bind without unlink | `src/server/uds_daemon.blood` |
| SDR-0004 | Accepted | Kernel peer UID auth via `SO_PEERCRED` / `getpeereid` | `src/server/uds_daemon.blood` |
| SDR-0005 | Accepted | Pre-allocation frame validation & `EPIPE`/`ECONNRESET` containment | `src/server/uds_daemon.blood` |
| SDR-0006 | Accepted | Hardened 5-verb MCP stdio server with `deny_unknown_fields` | `src/server/mcp_server.blood` |
| SDR-0007 | Accepted with Limitation | Live Telltale UDS egress validation, `0700` gate & silent degradation | `src/telemetry/telltale.blood`, `src/telemetry/telltale_uds.blood` |
| SDR-0008 | Accepted | Fail-closed `ChangeContract` & secret-taint scanning | `src/analysis/contract.blood` |
| SDR-0009 | Accepted | Zero shell execution & repository legacy-name hygiene test | repository-wide, `src/legacy_name_audit_tests.blood` |

## Summaries

### SDR-0001 — Repo-Root Confinement & Symlink TOCTOU Defence
- **Threat:** Path traversal (`..`, backslashes, absolute paths, NUL/control chars) or swapped intermediate directory symlinks escaping `repo_root`.
- **Decision:** Canonicalise `repo_root` with `std.sys.Fs.resolve`, validate every path component with `lstat`, open leaves with `.ReadNonBlockNoFollow` (`O_NOFOLLOW | O_NONBLOCK`), re-check intermediate directories, re-resolve `realpath`, and confirm `(dev, inode)` equality before reading.

### SDR-0002 — Hard Fail-Closed DoS Bounds
- **Threat:** Memory exhaustion, deep directory recursion, or oversized IPC payloads.
- **Decision:** Enforce explicit caps at every boundary (`50,000` files, `64` dir depth, `100,000` dir entries, `16 MiB` file, `2,047`-byte default capsule, `256` contract findings/file, `64 KiB`/`1 MiB` daemon frames, `16 MiB` MCP frames, `64 KiB` telemetry payloads, `4,096`-byte telemetry responses, `104`-byte socket paths).

### SDR-0003 — Strict `0700` Parent Dir & Atomic `0600` UDS Bind
- **Threat:** Rogue local users swapping, snooping, or pre-creating daemon sockets in shared or permissive directories.
- **Decision:** Require a non-symlink `.Dir` parent with exact `(mode & 0o7777) == 0o700` (`is_strict_dir_mode_0700`, rejecting `0`, group/other, and special bits), reject pre-existing entries/symlinks via `verify_socket_path_unbound` without blind unlinking, and bind atomically with mode `0600` via `std.sys.Unix.listen_with_mode`.
- **Limitation:** Blood `0.0.26` `std.sys.Fs.lstat` omits `st_uid`; Sightline avoids shelling out to `/usr/bin/stat` and pairs strict `0700` mode verification with `listen_with_mode` and kernel peer UID checks.

### SDR-0004 — Kernel Peer UID Authentication (`SO_PEERCRED` / `getpeereid`)
- **Threat:** Unauthorised local processes connecting to the daemon socket.
- **Decision:** Resolve the server's own effective UID via `detect_current_uid()` (transient `std.sys.Unix.pair()` + `std.sys.Unix.peer` + `std.os.UnixPeer.uid`) and verify every accepted connection matches `expected_uid`, failing closed with `.UnauthorisedPeer` and incrementing `DaemonStats.auth_rejected`.

### SDR-0005 — Pre-Allocation Frame Validation & Error Containment
- **Threat:** Length-prefix allocation bombs and crashing accept loops under `EPIPE` / `ECONNRESET` or peer disconnects.
- **Decision:** Decode the 4-byte big-endian frame header and reject `0` or `> limit` *before* allocating the payload buffer. Contain all per-connection faults inside `handle_one_conn`, record counts in `DaemonStats`, close the active descriptor, and break cleanly only after `16` consecutive transient accept errors.

### SDR-0006 — Hardened 5-Verb MCP Stdio Server
- **Threat:** Parameter smuggling, malformed JSON-RPC payloads, stdout/stderr protocol corruption, or excessive tool authority.
- **Decision:** Confine MCP to five explicit tools (`sightline_index` plus four read-only tools), apply `@std.Json(deny_unknown_fields)` and `additionalProperties: false`, return `-32602` on invalid params, suppress all stderr chatter, and enforce `HARD_MCP_MAX_MESSAGE_BYTES = 16 MiB`.

### SDR-0007 — Live Telltale UDS Egress Validation & Silent Degradation
- **Threat:** Socket redirection via relative cwd or env/flag injection, insecure collector directories, form-parameter/CRLF injection, hung CLI commands from stalled collectors, or oversized responses.
- **Decision:** Validate precedence (`--no-telltale` > `--telltale-uds` > `TELLTALE_UDS` > `$XDG_RUNTIME_DIR/telltale.sock`), absolute `<= 104`-byte paths, `check_uds_parent_0700` (non-symlink `0700` dir + non-symlink `.Other` socket entry), strict `sightline_[a-z0-9_]+` names, bounded labels, form-encoded `POST /v1/ingest` bodies, immediate `set_nonblocking(fd, true)` after `Unix.connect`, `std.sys.Poll`-bounded write/read with monotonic deadline (`100 ms` default, `5,000 ms` max), `4,096`-byte response cap, `defer` close, and silent failure degradation on CLI invocations.
- **Limitation:** `Unix.connect` lacks `SOCK_NONBLOCK` in Blood `0.0.26`; `is_mode_0700` in `telltale.blood` masks `0o777` (unlike `uds_daemon.blood`'s `0o7777`); and `serve_mcp_stdio_default` currently uses the pure `BoundedUnixTransport` stub.

### SDR-0008 — Fail-Closed `ChangeContract` & Secret-Taint Verification
- **Threat:** Silent effect escalation, breaking export removal, weakened tests, or hardcoded credentials disguised by comments, lifetimes, ternary colons, or finding-cap saturation.
- **Decision:** Enforce per-function algebraic effect monotonicity, public-surface diffing, test/assertion monotonicity, language-aware secret-taint lexing (never suppressing recognised prefixes in test fixtures), and fail-closed `TooManyFindings` at `MAX_FINDINGS_PER_FILE = 256`.

### SDR-0009 — Zero Shell Execution & Hygiene Regression Guard
- **Threat:** Command injection via filenames, socket paths, or untrusted repository contents, plus accidental re-introduction of internal legacy identifiers.
- **Decision:** Ban shell commands and external subprocesses across all runtime paths, and enforce identifier hygiene across docs, skill, config, benchmarks, and sources via `src/legacy_name_audit_tests.blood`.

## Related Documentation

- [SECURITY.md](../../SECURITY.md)
- [ARCHITECTURE.md](../../ARCHITECTURE.md)
- [docs/THREAT_MODEL.md](../THREAT_MODEL.md)
- [docs/adr/INDEX.md](../adr/INDEX.md)
