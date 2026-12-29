# Sightline — 60-Second Agent-First Quickstart

Get from source to exact polyglot impact closures, `<2 KiB` Signature Capsules, affected-test selection, AST change-contract checks, and a consolidated 5-verb stdio MCP server in about a minute.

Sightline is pure Blood (`0.0.26`), zero external runtimes, under 3.5 MB native, and released under the [MIT Licence](LICENSE). It analyses **Blood, Rust, Go, TypeScript/JavaScript, and Python** identically.

## 1. Build & Sanity-Check (15 s)

From the Sightline repository root (requires Blood `0.0.26` and `bandage`):

```bash
blood build --opt z --lto full -o sightline
./sightline --version
./sightline --no-telltale doctor --repo .
```

Expected: `sightline 0.1.0` and a JSON `doctor` report showing `repo_root_ok: true`, supported languages, and active DoS bounds.

> **Tip:** Pass `--no-telltale` whenever no local Telltale collector socket is running. Even without that flag, Sightline silently degrades to a no-op if Telltale is absent or insecure.

## 2. Connect Your AI Agent via MCP (15 s)

Sightline's primary agent interface is its zero-shell, newline-delimited JSON-RPC stdio MCP server. Add it to any MCP-compatible client configuration (use the full path to `sightline` if it is not on `PATH`):

```json
{
  "mcpServers": {
    "sightline": {
      "command": "sightline",
      "args": ["mcp"]
    }
  }
}
```

### The 5 Consolidated MCP Tools

All five tools enforce strict unknown-field rejection (`additionalProperties: false`), never write extraneous output to stdout or stderr, and declare `destructive_hint: false`, `idempotent_hint: true`, and `open_world_hint: false`.

| Tool | Mode | Key Arguments | Purpose |
| --- | --- | --- | --- |
| `sightline_index` | Read-write | `repo_root`, `db_path`, optional `max_files`, `max_file_bytes`, `max_dir_depth` | Incrementally index a confined repo into SQLite and cache the session `RepoGraph` |
| `sightline_closure` | Read-only | `seeds`, optional `graph`, `max_depth`, `max_files`, `include_unmatched_calls` | Compute transitive reverse-import and reverse-call impact closure |
| `sightline_capsule` | Read-only | optional `task_id`, `tree_sha`, `owned_files`, `budget_bytes`, `graph`, `closure` | Emit a deterministic, byte-budgeted `<2 KiB` Signature Capsule |
| `sightline_tests` | Read-only | `seeds`, optional `graph`, `max_depth`, `max_files`, `include_unmatched_calls` | Select affected test files and test symbols |
| `sightline_contract` | Read-only | `before_graph`, `after_graph`, optional `before_sources`, `after_sources`, `policy` | Verify effect monotonicity, export surface diff, test monotonicity, and secret taint |

**Typical agent session:** call `sightline_index` once at the start (which caches `active_graph` in memory), then call `sightline_closure`, `sightline_capsule`, and `sightline_tests` without re-sending the graph on every turn.

A ready-to-use, editor-agnostic agent skill file is also bundled at [skills/sightline/SKILL.md](skills/sightline/SKILL.md).

## 3. Run the Core Agent Loop via CLI (20 s)

Use this workflow directly from any terminal or scripted agent harness:

```bash
# 1. Build or refresh the incremental SQLite WAL index (.sightline/index.db)
./sightline --no-telltale index --repo .

# 2. Look up a symbol by name or repo-relative path
./sightline --no-telltale query --repo . --name parse_cli
./sightline --no-telltale query --repo . --path src/main.blood

# 3. Compute exact transitive impact closure before editing
./sightline --no-telltale closure --repo . --seed src/parser/blood.blood

# 4. Generate a <2 KiB Signature Capsule for owned files
./sightline --no-telltale capsule --repo . --own src/main.blood --task-id 1 --budget 1800

# 5. Select only affected test files and test symbols
./sightline --no-telltale tests --repo . --seed src/analysis/closure.blood

# 6. Verify the change contract between two directory snapshots
./sightline --no-telltale contract --before ./before_snap --after ./after_snap
```

Defaults: `--repo .`, `--db .sightline/index.db`, `--budget 2047` bytes, `--limit 64` query matches. Global flags (`--no-telltale`, `--telltale-uds <path>`, `-h`/`--help`, `-V`/`--version`) work before or after any subcommand; flag parsing stops at `--`.

> **Important:** `sightline contract` requires **directory** snapshots (`--before <dir> --after <dir>`). Passing `.json` graph files is rejected with exit code `2` so secret-taint and assertion-monotonicity checks always run against real source files.

## 4. Optional: Hardened Local Query Daemon (10 s)

If multiple local tools need fast read-only symbol queries (`ping`, `stats`, `find_symbol`), start the UDS daemon inside a strict owner-only `0700` directory:

```bash
mkdir -p /tmp/sightline-run
chmod 0700 /tmp/sightline-run
./sightline --no-telltale daemon \
  --socket /tmp/sightline-run/sightline.sock \
  --repo .
```

The daemon binds atomically with mode `0600`, rejects pre-existing sockets or symlinks at the target path, authenticates every peer via kernel UID credentials (`SO_PEERCRED` / `getpeereid`), validates length-prefixed frame headers before allocation, and caps query responses at `64` matches.

## Agent Guardrails & Interpreting Output

### Exit Codes

| Exit Code | Meaning |
| --- | --- |
| `0` | Success (including a clean `contract` report with `passed: true`) |
| `1` | Runtime error or `contract` violation (`passed: false`) |
| `2` | CLI usage error (unknown command/flag, missing value, `.json` passed to `contract`) |

### Handling `truncated: true`

When `closure`, `capsule`, or `query` JSON returns `"truncated": true`, additional symbols, files, or matches exceeded the configured cap or byte budget. Narrow your `--seed` / `--own` list, split the task, or raise the limit intentionally rather than assuming the output is exhaustive.

### `contract` Violation Kinds

When `sightline contract` exits `1`, inspect every entry in `report.violations`:

| Kind | Meaning |
| --- | --- |
| `EffectEscalation` | A function gained new declared capabilities (`needs`) or failures (`fails`) |
| `ExportRemoved` | A previously public/exported symbol was deleted |
| `ExportNarrowed` | Visibility narrowed from public to private/internal |
| `ExportSignatureChanged` | An exported symbol's signature or fields changed |
| `TestRemoved` | An existing test disappeared |
| `TestWeakened` | A test's assertion count decreased |
| `HardcodedSecret` | A credential-like literal or recognised prefix appeared outside allowed test fixtures |

### Confinement & Telemetry Rules

- **Never bypass confinement errors** (`PathTraversal`, `SymlinkDenied`, `FileTooLarge`, `InsecureParentDir`). Fix the offending path, symlink, or directory permission instead.
- **Optional telemetry precedence:** `--no-telltale` > `--telltale-uds <path>` > `TELLTALE_UDS` > `$XDG_RUNTIME_DIR/telltale.sock`.

## Supported Languages

| Language | Extensions |
| --- | --- |
| Blood | `.blood` |
| Rust | `.rs` |
| Go | `.go` |
| TypeScript / JavaScript | `.ts`, `.tsx`, `.js`, `.jsx`, `.mjs`, `.cjs` |
| Python | `.py`, `.pyi` |

## Next Steps

- [README.md](README.md) — full CLI reference, benchmarks, and emitted telemetry metrics
- [skills/sightline/SKILL.md](skills/sightline/SKILL.md) — bundled agent skill instructions
- [CONTRIBUTING.md](CONTRIBUTING.md) — engineering standards, testing rules, and pull request checklist
- [ARCHITECTURE.md](ARCHITECTURE.md) — layer ordering, IR design, and module responsibilities
- [SECURITY.md](SECURITY.md) & [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md) — confinement guarantees, DoS bounds, and threat model
- [benchmarks/RESULTS.md](benchmarks/RESULTS.md) — verified latency, RSS, and binary-size results
- [LICENSE](LICENSE) — MIT Licence
