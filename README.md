# Sightline

A tiny, security-first, zero-dependency polyglot AST symbol-graph and change-contract engine written in pure Blood (`0.0.25`) under the MIT licence.

Sightline works identically across **Blood, Rust, Go, TypeScript/JavaScript, and Python** — zero language lock-in, zero external runtimes, sub-5 MB native binary target, and strict security confinement from day one.

## What It Gives Any Coding Agent or CI Pipeline

- **Exact Impacted-Files Closure:** Trace transitive callers, imports, and affected tests before an edit lands.
- **`<2 KiB` Signature Capsules:** Serve compact, exact symbol signatures, struct fields, and effect sets instead of flooding context windows with whole files.
- **AST `ChangeContract` & Secret-Taint Verifier:** Check effect monotonicity, public surface diffs, test anti-weakening, and AST-aware secret taint in milliseconds.
- **Hardened Local Surface:** Strict repo-root path-traversal and symlink confinement, bounded file/depth DoS limits, `0700` Unix socket (`SO_PEERCRED` UID auth), zero shell execution, and a 5-verb stdio MCP server.
- **Native Optional Telltale Telemetry:** Emits `sightline_*` metrics over `telltale.sock` from the first build, silently degrading to a zero-overhead no-op when Telltale is absent or disabled (`--no-telltale`).

## Quick Check

```bash
blood check && bandage && blood test
```
