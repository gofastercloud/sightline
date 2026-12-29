# Sightline

A tiny, security-first, zero-dependency polyglot AST symbol-graph and change-contract engine written in pure Blood (`0.0.26`) under the MIT licence.

Sightline works identically across **Blood, Rust, Go, TypeScript/JavaScript, and Python** — zero language lock-in, zero external runtimes, **3.39 MB (3.24 MiB)** native binary with `--opt z --lto full` (32% under the 5 MB target), and strict security confinement from day one.

## Capabilities

- **Exact Impacted-Files Closure:** Trace transitive reverse-import and reverse-call dependencies and select affected tests before a change lands.
- **`<2 KiB` Signature Capsules:** Emit deterministic, byte-budgeted JSON capsules (`2047`-byte default) with exact symbol signatures, struct fields, and effect sets instead of flooding context windows with whole files.
- **AST `ChangeContract` & Secret-Taint Verifier:** Check per-function effect monotonicity, exported-surface diffs, test anti-weakening, and comment/string/lifetime-aware secret taint (distinguishing production literals from synthetic test fixtures).
- **Hardened Local Surface:** Strict repo-root path-traversal and symlink TOCTOU confinement, bounded file/depth/symbol DoS limits, `0700` directory / `0600` socket Unix domain daemon with kernel peer UID authentication, zero shell execution, and a consolidated 5-verb stdio MCP server.
- **Optional Telltale Telemetry:** Emits `sightline_*` metrics over `telltale.sock` when enabled, silently degrading to a zero-overhead no-op when Telltale is absent, insecure, or disabled (`--no-telltale`).

## Quick Start

```bash
# Build, check, enforce layer rules, and run tests
blood check && bandage && blood test
blood build --opt z --lto full -o sightline   # 3.39 MB (3.24 MiB) native binary
```

## CLI Reference

Global flags accepted before or after any subcommand (parsing stops at `--`):

- `--telltale-uds <path>` — override the Telltale Unix domain socket path
- `--no-telltale` — disable optional Telltale telemetry completely
- `-h, --help` — display concise usage text
- `-V, --version` — print version banner (`sightline 0.1.0`)

### Subcommands

| Command | Purpose | Key Options |
| --- | --- | --- |
| `index` | Incrementally index a repo into SQLite WAL cache | `--repo <dir>`, `--db <path>`, `--max-files`, `--max-file-bytes`, `--max-dir-depth` |
| `query` | Query symbols by name or repo-relative path | `--repo <dir>`, `--db <path>`, `--name <sym>`, `--path <file>`, `--limit <n>` |
| `closure` | Compute transitive reverse-import/call impact closure | `--seed <path>` (repeatable or positional), `--max-depth`, `--max-files`, `--exact-calls` |
| `capsule` | Generate a `<2 KiB` Signature Capsule | `--own <path>` (repeatable or positional), `--task-id`, `--tree-sha`, `--budget` |
| `tests` | Select affected test files and symbols | `--seed <path>` (repeatable or positional), `--max-depth`, `--max-files`, `--exact-calls` |
| `contract` | Verify effects, exports, tests, and secret taint | `--before <dir>`, `--after <dir>` (`.json` graph inputs rejected), `--allow-effect-escalation`, `--allow-export-break`, `--allow-test-removal` |
| `daemon` | Serve read-only queries on a `0700`/`0600` UDS | `--socket <path>`, `--repo <dir>`, `--db <path>`, `--max-frame-bytes`, `--max-connections` |
| `mcp` | Run the consolidated 5-verb stdio MCP server | `--max-message-bytes`, `--max-files`, `--max-file-bytes`, `--max-dir-depth` |
| `doctor` | Report confinement, telemetry socket, and bounds | `--repo <dir>`, `--db <path>` |

Defaults: `--repo .`, `--db .sightline/index.db`, `--budget 2047`, `--limit 64`.

### Examples

```bash
# Index the current repository (telemetry disabled)
sightline --no-telltale index --repo .

# Find symbols affected by editing src/parser/blood.blood
sightline closure --seed src/parser/blood.blood

# Emit a <2 KiB signature capsule for an editing task
sightline capsule --own src/main.blood --task-id 42 --budget 1800

# Select only affected test files and test symbols
sightline tests --seed src/analysis/closure.blood

# Verify a change contract between two snapshots (exits 1 on violation)
sightline contract --before ./before_snap --after ./after_snap

# Start the consolidated stdio MCP server for any MCP-capable agent
sightline mcp
```

## MCP Server (5 Consolidated Verbs)

`sightline mcp` speaks newline-delimited JSON-RPC over stdio with zero shell execution and zero extraneous stderr output:

| Tool | Read-Only | Purpose |
| --- | --- | --- |
| `sightline_index` | No | Incrementally index a confined repo into SQLite and cache the `RepoGraph` |
| `sightline_closure` | Yes | Compute transitive reverse-import and reverse-call impact closure |
| `sightline_capsule` | Yes | Build a deterministic, byte-budgeted Signature Capsule |
| `sightline_tests` | Yes | Select affected test files and test symbols |
| `sightline_contract` | Yes | Verify effect monotonicity, export diff, test monotonicity, and secret taint |

## Benchmarks & Binary Size

Verified on macOS arm64 (Apple M5, Blood `0.0.26`, `--opt z --lto full`, 3.39 MB binary linking only `libSystem.B.dylib`; 3 cold + 5 warm runs). Reproduce with `./benchmarks/bench_sightline.sh`. Full methodology, binary size audit, real differing contract results, and live Telltale metric capture are recorded in [benchmarks/RESULTS.md](benchmarks/RESULTS.md).

| Language | Corpus | Files | Symbols | Cold Median | Warm Median | Cache Hit | Peak RSS (Cold) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Blood | `sightline (.)` | 27 | 815 | 84.35 ms | 14.96 ms | 100.0% | 13.12 MiB |
| Go | Go stdlib `net/http` | 158 | 5,229 | 154.79 ms | 31.95 ms | 100.0% | 40.95 MiB |
| TS/JS | `npm/lib` | 137 | 1,140 | 67.16 ms | 12.75 ms | 100.0% | 10.94 MiB |
| Python | Python stdlib `asyncio` | 35 | 1,114 | 71.54 ms | 11.44 ms | 100.0% | 10.55 MiB |

Capsule generation (`src/main.blood`): `13.50 ms`, `2,031 bytes` (within the `2,047`-byte budget). Affected-test selection (`src/analysis/closure.blood`): `13.69 ms` (5 test files, 35 tests). Real differing `contract` verification: `106.62 ms` clean (exit `0`, 0 violations) and `107.90 ms` violation (exit `1`, 5 violations; `1 ms` contract engine).

## Bundled Agent Skill

A generic, editor-agnostic agent skill is included at [skills/sightline/SKILL.md](skills/sightline/SKILL.md).

## Documentation

- [ARCHITECTURE.md](ARCHITECTURE.md) — module layers, data flow, IR, and extension points
- [SECURITY.md](SECURITY.md) — threat model, confinement guarantees, bounds, and limitations
- [SPEC.md](SPEC.md) — concise v0.1 technical specification
- [LICENSE](LICENSE) — MIT Licence

## Supported Languages

| Language | Extensions | Extracted Constructs |
| --- | --- | --- |
| Blood | `.blood` | `namespace`, `pub`/`priv`, `needs`, `fails`, structs/enums/services/layers, `test "..."`, imports, calls |
| Rust | `.rs` | `pub`/visibility, functions/structs/enums/traits/impls, `use`/`mod`, calls, `#[test]` |
| Go | `.go` | exported/unexported funcs/methods/types/interfaces, imports, calls, `func Test*` |
| TypeScript / JavaScript | `.ts`, `.tsx`, `.js`, `.jsx`, `.mjs`, `.cjs` | exports, classes/interfaces/functions, imports, calls, `describe`/`it`/`test` |
| Python | `.py`, `.pyi` | classes/functions/methods, imports, calls, `def test_*` |

## Telemetry Configuration

Precedence: `--no-telltale` > `--telltale-uds <path>` > `TELLTALE_UDS` > `$XDG_RUNTIME_DIR/telltale.sock`.

Emitted metrics: `sightline_index_ms`, `sightline_files_indexed`, `sightline_symbols_total`, `sightline_capsule_bytes`, `sightline_contract_ms`, `sightline_contract_violations_total`.

## Licence

Released under the [MIT Licence](LICENSE). Copyright (c) 2026 Bordersquirrel.
