# Contributing to Sightline

Thank you for your interest in contributing to **Sightline** — a tiny, security-first, zero-dependency polyglot AST symbol-graph and change-contract engine written in pure Blood (`0.0.26`) under the [MIT Licence](LICENSE).

Sightline optimises for three priorities in strict order:

1. **Security first** — fail-closed repo-root confinement, strict DoS bounds, zero shell execution, and hardened local IPC.
2. **Speed and small binary size** — incremental SHA-256 caching, deterministic bounded output, and a native binary well under 5 MB.
3. **Polyglot parity** — identical symbol-graph IR and contract semantics across Blood, Rust, Go, TypeScript/JavaScript, and Python.

## Prerequisites & Local Setup

- **Blood toolchain:** `0.0.26` (pinned in [package.blood](package.blood)).
- **Architecture linter:** `bandage` (configured in [bandage.toml](bandage.toml)).
- **Optional pre-push hook:** enable the repository's `.githooks/pre-push` hook so the full gate runs automatically before every push:

```bash
git config core.hooksPath .githooks
```

Verify your environment from the repository root:

```bash
blood check && bandage && blood test
blood build --opt z --lto full -o sightline
```

## Repository Layout & Layer Rules

Sightline enforces strict downward-only dependencies via [bandage.toml](bandage.toml). No lower layer may import a higher layer.

| Layer | Directory / File | Responsibility |
| --- | --- | --- |
| `sightline.main` | `src/main.blood` | CLI argument parsing, global telemetry flags, command dispatch |
| `sightline.server` | `src/server/` | Hardened `0700`/`0600` UDS daemon and 5-verb stdio MCP server |
| `sightline.telemetry` | `src/telemetry/` | Optional `sightline_*` Telltale telemetry seam and live UDS egress |
| `sightline.analysis` | `src/analysis/` | Impact closure, affected tests, Signature Capsules, `ChangeContract` |
| `sightline.index` | `src/index/` | Confined walker, SHA-256 hashing, incremental `bsqlite` WAL store |
| `sightline.parser` | `src/parser/` | Bounded polyglot extractors (Blood, Rust, Go, TS/JS, Python) |
| `sightline.model` | `src/model/` | Immutable canonical symbol-graph IR and hard DoS bounds |

See [ARCHITECTURE.md](ARCHITECTURE.md), [docs/adr/INDEX.md](docs/adr/INDEX.md), and [docs/sdr/INDEX.md](docs/sdr/INDEX.md) for architectural rationale and landed decisions.

## Engineering Standards

### Toolchain & First-Party Packages

- Target the pinned **Blood `0.0.26`** toolchain declared in [package.blood](package.blood).
- Reuse verified first-party packages (`bsqlite`, `mcp`, `mcp.stdio`, `jsonrpc`, `yaml`, `cache`, `log`, and test-only `verify`). Do not hand-roll JSON-RPC, MCP, YAML, or SQLite parsers.
- Do not add shell execution, external parser binaries, or unnecessary runtime dependencies.

### Blood `0.0.26` Ownership Idioms

- There is no `let mut` syntax in Blood `0.0.26`; plain `let` locals are reassignable.
- Bare function parameters (`fn f(x: T)`) and indexed reads (`v[i]`) are read-only borrows. Clone explicitly only when returning or moving out of a borrowed view.
- Keep `needs { ... }` and `fails { ... }` effect sets as tight as possible. Avoid broadening a function's effect surface without clear justification.

### File Size, Complexity & Lint Limits

- **New production files:** `<= 450` non-blank LOC (`<= 420` target).
- **Test files (`*_tests.blood`):** `<= 600` non-blank LOC with **zero `pub` items**.
- **Complexity cap:** keep every function within `bandage.toml` `[complexity] max = 25`.
- **Anti-slop rules:** resolve `unused-variant`, `duplicate-function`, and `new-access` errors; treat `untested-change`, `unused-file`, `unused-function`, `unused-type`, `unused-const`, and `test-only-definition` warnings as signals to clean up before opening a pull request.
- **Lexicon check:** [blood-lint.json](blood-lint.json) enables lexicon checks across sources.

### Security Hygiene

Every change touching filesystem access, parsing, IPC, MCP schemas, or contract verification must preserve Sightline's fail-closed invariants documented in [SECURITY.md](SECURITY.md) and [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md):

- **Confinement:** canonicalise `repo_root`, reject traversal segments (`..`, backslashes, absolute paths, NUL/control bytes), skip symlinks, and enforce `O_NOFOLLOW` + `(dev, inode)` verification on confined reads.
- **Bounded work:** enforce explicit hard caps on file counts, file sizes, recursion depth, symbols, edges, frames, and findings. Validate frame sizes before allocating buffers.
- **Strict schemas:** keep `@std.Json(deny_unknown_fields)` and `additionalProperties: false` on MCP tool inputs. Never write diagnostics or banners to stdout/stderr during stdio MCP operation.
- **Credential-like literal hygiene:** never assign non-placeholder string literals to identifiers containing `TOKEN`, `KEY`, `SECRET`, `PASS`, `PASSWD`, or `BEARER` (including in test fixtures). Use neutral names (`sample_hdr`, `auth_cred`, `probe_val`) or assemble synthetic test prefixes dynamically. Never commit PEM headers or private-key blocks.
- **Error handling:** fail closed on invalid input, malformed frames, unauthorised peers, and limit overflows. Never swallow security errors to make a path appear green.

### Prose, Spelling & Naming

- Use **Australian English spelling** in all prose, comments, and documentation (for example: `normalise`, `serialise`, `prioritise`, `behaviour`, `colour`, `optimise`, `centre`, `analyse`, `organise`, `recognise`, `initialise`, `synchronise`, `licence` as noun, `defence` as noun).
- Keep documentation free of residual legacy identifiers; `src/legacy_name_audit_tests.blood` verifies this automatically across docs, skills, configuration, and source files.

## Testing & Verification

### Deterministic Unit Tests

Unit and integration tests must be fast, offline, and deterministic:

- **Zero wall-clock sleeps** and **zero elapsed-duration assertions** in unit tests.
- Use virtualised capabilities and deterministic adapters: `std.sys.Stdio.Capture`, `std.sys.Clock.Test`, `std.sys.MemFs`, mock `DaemonTransport`, mock `TelltaleTransport`, and temporary directories (`std.r#test.TempDir`).
- Place tests in `*_tests.blood` beside the module under test, with zero `pub` items.
- For isolated test databases, set `BLOOD_DB` (for example `BLOOD_DB=/tmp/sightline-test.db blood test`).

### Pre-Push Gate

Run the full verification gate before submitting changes (identical to `.githooks/pre-push`):

```bash
blood check && bandage && blood test
```

### Self-Checking with Sightline

You can dogfood Sightline on your own changes to verify scope, affected tests, and contract invariants:

```bash
./sightline --no-telltale index --repo .
./sightline --no-telltale closure --repo . --seed src/analysis/capsule.blood
./sightline --no-telltale tests --repo . --seed src/analysis/capsule.blood
./sightline --no-telltale contract --before <before_dir> --after <after_dir>
```

### Benchmarks

For changes affecting parser throughput, indexing, graph traversal, capsule serialisation, or binary size, run the benchmark suite and note before/after numbers in your pull request:

```bash
./benchmarks/bench_sightline.sh
```

See [benchmarks/RESULTS.md](benchmarks/RESULTS.md) for current baselines and methodology.

## Extending Sightline

### Adding or Updating a Language Extractor

1. If introducing a new language, add its variant and canonical extension mapping in `src/model/graph.blood`.
2. Implement or update a bounded, comment/string-aware extractor in `src/parser/` producing canonical `FileIndex` values through `sightline.model`.
3. Extract visibility, declarations, imports, call sites, and test markers consistently with existing languages.
4. Keep secret-taint scanning in `src/analysis/contract.blood` aware of the language's comments, strings, and assignment syntax.
5. Add deterministic parser and contract fixture tests in the matching `*_tests.blood` file (with zero `pub` items).
6. Update the supported-language tables in [README.md](README.md) and [QUICKSTART.md](QUICKSTART.md).

### Changing CLI Flags, MCP Tools, or Limits

- Keep CLI flags, defaults, and exit codes (`0` success, `1` runtime/contract failure, `2` usage error) documented in [README.md](README.md) and [QUICKSTART.md](QUICKSTART.md).
- Keep the MCP server surface tight (currently five consolidated tools). Any schema change must preserve strict unknown-field rejection and read-only annotations where applicable.
- Update [SECURITY.md](SECURITY.md) and [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md) whenever a DoS bound, confinement check, or IPC behaviour changes.
- Record non-trivial architectural or security decisions in [docs/adr/INDEX.md](docs/adr/INDEX.md) or [docs/sdr/INDEX.md](docs/sdr/INDEX.md).

## Submitting Issues & Pull Requests

### Bug Reports & Feature Proposals

Include enough detail to reproduce or evaluate the request quickly:

- Affected subcommand, MCP tool, or module path.
- Operating system, CPU architecture, and Blood toolchain version (`blood --version`).
- Minimal reproduction steps and observed vs expected JSON output or exit code.
- For feature proposals, explain how the change fits Sightline's security-first, bounded, polyglot scope.

### Commit Style

Use concise Conventional Commits matching the repository's history:

- `feat:` — new user-facing capability
- `fix:` — bug fix or hardening correction
- `docs:` — documentation, comments, or agent skill updates
- `test:` — new or strengthened deterministic tests
- `refactor:` — structural change without behaviour change
- `perf:` — measured speed or binary-size optimisation
- `chore:` — maintenance, tooling, or configuration

### Pull Request Checklist

- [ ] Change is focused and stays strictly within the appropriate `bandage.toml` layer(s).
- [ ] `blood check && bandage && blood test` passes cleanly.
- [ ] New production files are `<= 450` non-blank LOC and test files are `<= 600` non-blank LOC with zero `pub` items.
- [ ] Zero wall-clock sleeps or timing assertions were added to tests.
- [ ] No non-placeholder secret-like literals, PEM headers, shell invocations, or unguarded filesystem/IPC paths were introduced.
- [ ] Prose and comments use Australian spelling.
- [ ] Relevant documentation ([README.md](README.md), [QUICKSTART.md](QUICKSTART.md), [ARCHITECTURE.md](ARCHITECTURE.md), [SECURITY.md](SECURITY.md)) is updated where behaviour changed.
- [ ] If binary size or hot-path performance changed, `./benchmarks/bench_sightline.sh` results are summarised in the PR description.

## Reporting Security Vulnerabilities

Do **not** open a public issue containing exploit details. Report suspected vulnerabilities privately following the process in [SECURITY.md](SECURITY.md), including reproduction steps, affected subcommand or module, and platform/toolchain details.

## Community & Code of Conduct

Sightline welcomes thoughtful, constructive contributions from people and coding agents alike. Keep reviews technical, direct, and respectful: critique code and invariants rather than contributors, assume good intent, and back performance or security claims with reproducible evidence.

## Licence

Sightline is released under the [MIT Licence](LICENSE). Copyright (c) 2026 Bordersquirrel.

By submitting a contribution to Sightline, you agree that it is licensed under the same MIT Licence.
