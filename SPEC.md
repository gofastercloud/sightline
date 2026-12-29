# Sightline — Technical Specification (v0.1)

**Package:** `bordersquirrel_sightline` (CLI: `sightline`)
**Licence:** MIT Open Source (public repository)
**Toolchain:** Blood `0.0.25` (generic polyglot engine; zero language lock-in)
**Priorities:** Security #1, speed and binary size close behind (`<5 MB` target), native optional Telltale telemetry from the first build.

## Modules

1. `src/model/graph.blood` — Immutable polyglot symbol-graph IR (`Language`: Blood/Rust/Go/TypeScript/Python, `SymbolId`, `SymbolKind`, `Visibility`, `EffectSet`, `SymbolNode`, `ImportEdge`, `CallEdge`, `FileIndex`, `RepoGraph`, deterministic JSON serialisation, hard bounds).
2. `src/parser/blood.blood` — Bounded, comment/string-aware Blood `0.0.25` symbol, `namespace`, `pub`/`priv`, `needs { ... }`, `fails { ... }`, `test "..."`, import, and call-site extractor.
3. `src/parser/polyglot_systems.blood` — Bounded, comment/string-aware Rust and Go symbol, visibility, import, call-site, and test-block (`#[test]`, `func Test*`) extractors.
4. `src/parser/polyglot_script.blood` — Bounded, comment/string/docstring-aware TypeScript/JS and Python symbol, export/import, call-site, and test-block (`describe`/`it`/`test`, `def test_*`) extractors.
5. `src/index/store.blood` — Security-hardened content-hashed incremental `RepoGraph` indexer (`pkg/bsqlite` WAL keyed by file SHA-256) enforcing strict repo-root path-traversal and symlink confinement plus max file size/count DoS bounds.
6. `src/analysis/closure.blood` & `src/analysis/capsule.blood` — Transitive change-scope / impacted-files closure, affected-test selector, and `<2 KiB` token-budgeted Signature Capsule generator.
7. `src/analysis/contract.blood` — Exact AST `ChangeContract` verifier (effect monotonicity, `pub`/export surface diff, test-monotonicity anti-weakening, AST-aware secret taint separating production literals from synthetic test fixtures).
8. `src/telemetry/telltale.blood` — First-class, native, optional Telltale emitter over `0700` UDS (`telltale.sock` / `TELLTALE_UDS` / `--telltale-uds` / `--no-telltale`) under `sightline_*` (`sightline_index_ms`, `sightline_files_indexed`, `sightline_symbols_total`, `sightline_capsule_bytes`, `sightline_contract_ms`, `sightline_contract_violations_total`); bounded non-blocking timeout, 100% silent no-op when absent or disabled.
9. `src/server/uds_daemon.blood` & `src/server/mcp_server.blood` — Hardened `0700` UDS query daemon (`SO_PEERCRED` UID auth, bounded frame sizes, zero shell exec) + consolidated 5-verb stdio MCP server (`sightline_index`, `sightline_closure`, `sightline_capsule`, `sightline_tests`, `sightline_contract`).
10. `src/main.blood` — CLI (`sightline index|query|closure|capsule|tests|contract|daemon|mcp|doctor`).
