# AGENTS.md — Sightline Engineering Rules

- **Pinned Blood toolchain:** `0.0.25` (declared in `package.blood`).
- **Pre-push gate:** `blood check && bandage && blood test`.
- **Australian spelling** in prose, comments, and documentation (`normalise`, `serialise`, `prioritise`, `behaviour`, `colour`, `optimise`, `centre`).
- **File size limits:** New production files `<= 450` non-blank LOC (`<= 420` target); test files `<= 600` non-blank LOC (`*_tests.blood` with zero `pub` items).
- **1P package discipline:** Use verified Blood `0.0.25` packages (`bsqlite`, `mcp`, `mcp.stdio`, `jsonrpc`, `yaml`, `cache`, `log`, `verify`) — never hand-roll JSON-RPC, MCP, YAML, or SQLite parsers.
- **Zero wall-clock sleeps in unit tests:** Use deterministic clocks, counters, and mock/trait adapters.
- **Security guard hygiene:** Never assign non-placeholder string literals to identifiers containing `TOKEN`, `KEY`, `SECRET`, `PASS`, `PASSWD`, or `BEARER` (including test fixtures). Build synthetic test prefixes dynamically or use neutral names (`sample_hdr`, `auth_cred`, `probe_val`). Never commit PEM headers (`-----BEGIN `).
- **Blood `0.0.25` ownership note:** There is NO `let mut` syntax — plain `let` locals are reassignable. Bare parameters (`fn f(x: T)`) and `v[i]` are read-only borrows; clone explicitly only when returning or moving out of a borrowed view.
- **Staged-module rule:** Foundational modules may land before `src/main.blood` wires CLI commands; do not add dummy callers outside `owned_files`.
