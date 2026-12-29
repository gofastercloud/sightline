# Sightline

A tiny, security-first, zero-dependency polyglot AST symbol-graph and change-contract engine written in pure Blood (`0.0.25`) under the MIT licence.

Sightline works identically across **Blood, Rust, Go, TypeScript/JavaScript, and Python** — zero language lock-in, zero external runtimes, sub-5 MB native binary target, and strict security confinement from day one.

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
blood build --opt -o sightline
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
