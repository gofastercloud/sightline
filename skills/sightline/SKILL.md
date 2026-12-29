---
name: sightline
description: Use Sightline to compute exact polyglot symbol impact closures, <2 KiB signature capsules, affected test selections, and AST change-contract checks before and after editing code.
license: MIT
---

# Sightline Agent Skill

Sightline is a local, polyglot AST symbol-graph and change-contract CLI/MCP engine supporting **Blood, Rust, Go, TypeScript/JavaScript, and Python**. Use it to keep context small, locate affected callers and tests accurately, and verify invariants before finishing a change.

## When to Use

- Before editing one or more files, to see transitive callers, imports, and affected tests.
- When preparing compact task context, using a `<2 KiB` Signature Capsule instead of reading whole unrelated files.
- After editing, to confirm no unintended effect escalation, exported API breakage, test weakening, or hardcoded secrets slipped in.

## Core Workflows

### CLI

Add `--no-telltale` if running in environments without a Telltale socket.

```bash
# 1. Build or refresh the incremental SQLite index
sightline index --repo .

# 2. Query symbols by name or repo-relative path
sightline query --repo . --name <symbol>
sightline query --repo . --path <rel/path>

# 3. Compute exact transitive impact closure
sightline closure --repo . --seed <rel/path>

# 4. Generate a <2 KiB Signature Capsule for owned files
sightline capsule --repo . --own <rel/path> --task-id <id> --budget 1800

# 5. Select only affected tests
sightline tests --repo . --seed <rel/path>

# 6. Verify change contract between before/after directory snapshots (exit 1 on violation; .json graph inputs are rejected with exit 2 so secret-taint and assertion checks always run)
sightline contract --before <before_dir> --after <after_dir>

# 7. Check repo confinement, telemetry socket, and limits
sightline doctor --repo .
```

### MCP Server

Configure any MCP-compatible client to launch:

```json
{
  "command": "sightline",
  "args": ["mcp"]
}
```

Available tools:
1. `sightline_index` — incrementally index a repository into SQLite and cache the graph.
2. `sightline_closure` — return reverse-import and reverse-call impact closure.
3. `sightline_capsule` — return a deterministic, byte-budgeted Signature Capsule.
4. `sightline_tests` — return affected test files and test symbols.
5. `sightline_contract` — verify effects, exported surface diffs, test monotonicity, and secret taint.

## Interpreting Results

- Treat `truncated: true` in `closure` or `capsule` outputs as a signal that additional symbols/files exceeded the configured cap; inspect directly or narrow seeds.
- On `sightline contract` exit code `1`, inspect every item in `report.violations`:
  - `EffectEscalation` — a function gained new declared capabilities or failures.
  - `ExportRemoved` / `ExportNarrowed` / `ExportSignatureChanged` — public API changed incompatibly.
  - `TestRemoved` / `TestWeakened` — a test disappeared or assertion count dropped.
  - `HardcodedSecret` — a credential-like literal or recognised prefix appeared outside allowed synthetic fixtures.
- Never bypass Sightline confinement errors (`PathTraversal`, `SymlinkDenied`, `FileTooLarge`, `InsecureParentDir`); resolve the underlying path or permission issue instead.
