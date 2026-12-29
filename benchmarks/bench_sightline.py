#!/usr/bin/env python3
"""Reproducible Sightline polyglot benchmark harness (stdlib only)."""

from __future__ import annotations

import argparse
import difflib
import json
import os
import platform
import shutil
import socket
import statistics
import subprocess
import sys
import sysconfig
import tempfile
import threading
import time
import urllib.parse
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


EXPECTED_METRICS = (
    "sightline_index_ms",
    "sightline_files_indexed",
    "sightline_symbols_total",
    "sightline_capsule_bytes",
    "sightline_contract_ms",
    "sightline_contract_violations_total",
)


@dataclass
class RunSample:
    wall_ms: float
    reported_ms: int
    peak_rss_bytes: int
    exit_code: int
    payload: dict[str, Any]


@dataclass
class RepoBenchResult:
    label: str
    language: str
    repo_display: str
    files_total: int
    symbols_total: int
    cold_wall_ms_median: float
    cold_wall_ms_p95: float
    cold_reported_ms_median: float
    warm_wall_ms_median: float
    warm_wall_ms_p95: float
    warm_reported_ms_median: float
    cache_hit_rate_pct: float
    cold_peak_rss_mib: float
    warm_peak_rss_mib: float
    db_bytes: int
    cold_files_per_sec: float
    cold_symbols_per_sec: float


def maxrss_to_bytes(raw: int) -> int:
    """Normalise wait4 ru_maxrss to bytes (macOS reports bytes, Linux KiB)."""
    if sys.platform == "darwin":
        return int(raw)
    return int(raw) * 1024


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])
    rank = (pct / 100.0) * (len(ordered) - 1)
    lo = int(rank)
    hi = min(lo + 1, len(ordered) - 1)
    frac = rank - lo
    return float(ordered[lo] + (ordered[hi] - ordered[lo]) * frac)


def run_with_rss(args: list[str], cwd: Path | None = None) -> tuple[int, str, str, float, int]:
    """Execute a subprocess and capture exact per-child peak RSS via os.wait4."""
    with tempfile.TemporaryFile(mode="w+b") as out_f, tempfile.TemporaryFile(mode="w+b") as err_f:
        t0 = time.perf_counter_ns()
        proc = subprocess.Popen(
            args,
            cwd=str(cwd) if cwd else None,
            stdout=out_f,
            stderr=err_f,
            stdin=subprocess.DEVNULL,
        )
        _, status, ru = os.wait4(proc.pid, 0)
        wall_ms = (time.perf_counter_ns() - t0) / 1_000_000.0
        exit_code = os.waitstatus_to_exitcode(status)
        out_f.seek(0)
        err_f.seek(0)
        stdout = out_f.read().decode("utf-8", errors="replace")
        stderr = err_f.read().decode("utf-8", errors="replace")
    return exit_code, stdout, stderr, wall_ms, maxrss_to_bytes(ru.ru_maxrss)


def parse_json_output(stdout: str) -> dict[str, Any]:
    text = stdout.strip()
    if not text:
        return {}
    return json.loads(text)


def remove_db_files(db_path: Path) -> None:
    for suffix in ("", "-wal", "-shm", ".before", ".before-wal", ".before-shm", ".after", ".after-wal", ".after-shm"):
        candidate = Path(f"{db_path}{suffix}")
        if candidate.exists():
            candidate.unlink()


def total_db_bytes(db_path: Path) -> int:
    total = 0
    for suffix in ("", "-wal", "-shm"):
        candidate = Path(f"{db_path}{suffix}")
        if candidate.exists():
            total += candidate.stat().st_size
    return total


def run_index_sample(binary: Path, repo: Path, db_path: Path, tel_args: list[str]) -> RunSample:
    cmd = [str(binary), *tel_args, "index", "--repo", str(repo), "--db", str(db_path)]
    rc, stdout, stderr, wall_ms, rss = run_with_rss(cmd)
    if rc != 0:
        raise RuntimeError(f"index failed ({rc}) for {repo}: {stderr.strip() or stdout.strip()}")
    payload = parse_json_output(stdout)
    return RunSample(
        wall_ms=wall_ms,
        reported_ms=int(payload.get("elapsed_ms", 0)),
        peak_rss_bytes=rss,
        exit_code=rc,
        payload=payload,
    )


def bench_repo(
    binary: Path,
    label: str,
    language: str,
    repo: Path,
    repo_display: str,
    work_dir: Path,
    cold_runs: int,
    warm_runs: int,
) -> RepoBenchResult:
    db_path = work_dir / f"{label}.db"
    cold_samples: list[RunSample] = []
    for _ in range(cold_runs):
        remove_db_files(db_path)
        cold_samples.append(run_index_sample(binary, repo, db_path, ["--no-telltale"]))

    warm_samples: list[RunSample] = []
    for _ in range(warm_runs):
        warm_samples.append(run_index_sample(binary, repo, db_path, ["--no-telltale"]))

    db_bytes = total_db_bytes(db_path)
    last_warm = warm_samples[-1].payload
    files_total = int(last_warm.get("files_total", 0))
    symbols_total = int(last_warm.get("symbols_total", 0))
    cache_hits = int(last_warm.get("cache_hits", 0))
    hit_rate = (cache_hits / files_total * 100.0) if files_total > 0 else 0.0

    cold_walls = [s.wall_ms for s in cold_samples]
    warm_walls = [s.wall_ms for s in warm_samples]
    cold_rep = [float(s.reported_ms) for s in cold_samples]
    warm_rep = [float(s.reported_ms) for s in warm_samples]
    cold_med = statistics.median(cold_walls)
    cold_sec = cold_med / 1000.0 if cold_med > 0 else 0.0

    return RepoBenchResult(
        label=label,
        language=language,
        repo_display=repo_display,
        files_total=files_total,
        symbols_total=symbols_total,
        cold_wall_ms_median=round(cold_med, 2),
        cold_wall_ms_p95=round(percentile(cold_walls, 95), 2),
        cold_reported_ms_median=round(statistics.median(cold_rep), 2),
        warm_wall_ms_median=round(statistics.median(warm_walls), 2),
        warm_wall_ms_p95=round(percentile(warm_walls, 95), 2),
        warm_reported_ms_median=round(statistics.median(warm_rep), 2),
        cache_hit_rate_pct=round(hit_rate, 2),
        cold_peak_rss_mib=round(max(s.peak_rss_bytes for s in cold_samples) / (1024 * 1024), 2),
        warm_peak_rss_mib=round(max(s.peak_rss_bytes for s in warm_samples) / (1024 * 1024), 2),
        db_bytes=db_bytes,
        cold_files_per_sec=round(files_total / cold_sec, 1) if cold_sec > 0 else 0.0,
        cold_symbols_per_sec=round(symbols_total / cold_sec, 1) if cold_sec > 0 else 0.0,
    )


def count_diff_lines(before_text: str, after_text: str) -> tuple[int, int]:
    added = 0
    removed = 0
    for line in difflib.unified_diff(before_text.splitlines(), after_text.splitlines(), lineterm=""):
        if line.startswith("+") and not line.startswith("+++"):
            added += 1
        elif line.startswith("-") and not line.startswith("---"):
            removed += 1
    return added, removed


def prepare_contract_snapshots(repo_root: Path, base_dir: Path) -> dict[str, Any]:
    """Create genuinely differing before/after snapshots from real Sightline sources."""
    src_graph = repo_root / "src" / "model" / "graph.blood"
    src_tests = repo_root / "src" / "model" / "graph_tests.blood"
    before_dir = base_dir / "before"
    clean_after = base_dir / "after_clean"
    viol_after = base_dir / "after_violation"
    for target in (before_dir, clean_after, viol_after):
        (target / "src" / "model").mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_graph, target / "src" / "model" / "graph.blood")
        shutil.copy2(src_tests, target / "src" / "model" / "graph_tests.blood")

    orig_graph = src_graph.read_text(encoding="utf-8")
    orig_tests = src_tests.read_text(encoding="utf-8")

    # Clean differing snapshot: adds a pure helper function and a matching test.
    clean_graph_text = (
        orig_graph.rstrip()
        + "\n\n/// Returns true when a symbol kind represents an executable test.\n"
        + "pub fn bench_is_test_symbol(kind: SymbolKind) -> bool { SymbolKind.is_test(kind) }\n"
    )
    clean_tests_text = (
        orig_tests.rstrip()
        + '\n\ntest "bench_is_test_symbol matches Test kind only" {\n'
        + "    assert(bench_is_test_symbol(.Test))\n"
        + "    assert(!bench_is_test_symbol(.Function))\n"
        + "}\n"
    )
    (clean_after / "src" / "model" / "graph.blood").write_text(clean_graph_text, encoding="utf-8")
    (clean_after / "src" / "model" / "graph_tests.blood").write_text(clean_tests_text, encoding="utf-8")

    # Violation differing snapshot: real effect escalation, export narrowing, and test removal.
    viol_graph_text = orig_graph
    eff_target = "pub fn SymbolKind.is_test(kind: SymbolKind) -> bool { kind == .Test }"
    eff_repl = "pub fn SymbolKind.is_test(kind: SymbolKind) -> bool needs { std.sys.Fs } { kind == .Test }"
    if eff_target not in viol_graph_text:
        raise RuntimeError("expected SymbolKind.is_test signature not found for contract fixture")
    viol_graph_text = viol_graph_text.replace(eff_target, eff_repl, 1)

    exp_target = "pub fn Visibility.is_exported(vis: Visibility) -> bool { vis == .Public }"
    exp_repl = "priv fn Visibility.is_exported(vis: Visibility) -> bool { vis == .Public }"
    if exp_target not in viol_graph_text:
        raise RuntimeError("expected Visibility.is_exported signature not found for contract fixture")
    viol_graph_text = viol_graph_text.replace(exp_target, exp_repl, 1)

    # Remove the last `test "..." { ... }` block from graph_tests.blood.
    marker = orig_tests.rfind('\ntest "')
    if marker <= 0:
        raise RuntimeError("expected test block not found in graph_tests.blood")
    viol_tests_text = orig_tests[:marker] + "\n"

    (viol_after / "src" / "model" / "graph.blood").write_text(viol_graph_text, encoding="utf-8")
    (viol_after / "src" / "model" / "graph_tests.blood").write_text(viol_tests_text, encoding="utf-8")

    cg_add, cg_rem = count_diff_lines(orig_graph, clean_graph_text)
    ct_add, ct_rem = count_diff_lines(orig_tests, clean_tests_text)
    vg_add, vg_rem = count_diff_lines(orig_graph, viol_graph_text)
    vt_add, vt_rem = count_diff_lines(orig_tests, viol_tests_text)

    return {
        "before_dir": before_dir,
        "clean_after_dir": clean_after,
        "viol_after_dir": viol_after,
        "clean_diff": {"files_changed": 2, "lines_added": cg_add + ct_add, "lines_removed": cg_rem + ct_rem},
        "violation_diff": {"files_changed": 2, "lines_added": vg_add + vt_add, "lines_removed": vg_rem + vt_rem},
    }


def bench_contract_case(
    binary: Path,
    before_dir: Path,
    after_dir: Path,
    db_path: Path,
    tel_args: list[str],
    expected_exit: int,
    diff_stats: dict[str, int],
) -> dict[str, Any]:
    remove_db_files(db_path)
    cmd = [str(binary), *tel_args, "contract", "--before", str(before_dir), "--after", str(after_dir), "--db", str(db_path)]
    rc, stdout, stderr, wall_ms, rss = run_with_rss(cmd)
    if rc != expected_exit:
        raise RuntimeError(f"contract expected exit {expected_exit}, got {rc}: {stderr.strip() or stdout.strip()}")
    payload = parse_json_output(stdout)
    report = payload.get("report", {})
    violations = report.get("violations", [])
    by_kind: dict[str, int] = {}
    for item in violations:
        kind = str(item.get("kind", "unknown"))
        by_kind[kind] = by_kind.get(kind, 0) + 1
    return {
        "exit_code": rc,
        "passed": bool(report.get("passed", False)),
        "wall_ms": round(wall_ms, 2),
        "reported_ms": int(payload.get("elapsed_ms", 0)),
        "peak_rss_mib": round(rss / (1024 * 1024), 2),
        "violations_total": len(violations),
        "violations_by_kind": by_kind,
        "diff": diff_stats,
    }


class TelltaleCaptureServer:
    """Minimal 0700 UDS HTTP/1.1 POST /v1/ingest collector for live telemetry verification."""

    def __init__(self, sock_path: Path) -> None:
        self.sock_path = sock_path
        self.samples: list[dict[str, Any]] = []
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._server.bind(str(sock_path))
        os.chmod(sock_path, 0o600)
        self._server.listen(16)
        self._server.settimeout(0.1)
        self._thread = threading.Thread(target=self._serve, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=2.0)
        self._server.close()

    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _ = self._server.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                self._handle_conn(conn)
            finally:
                conn.close()

    def _handle_conn(self, conn: socket.socket) -> None:
        conn.settimeout(1.0)
        buf = b""
        while b"\r\n\r\n" not in buf and len(buf) < 65536:
            chunk = conn.recv(4096)
            if not chunk:
                return
            buf += chunk
        head, _, rest = buf.partition(b"\r\n\r\n")
        content_len = 0
        for line in head.split(b"\r\n"):
            if line.lower().startswith(b"content-length:"):
                content_len = int(line.split(b":", 1)[1].strip())
        while len(rest) < content_len and len(rest) < 65536:
            chunk = conn.recv(4096)
            if not chunk:
                break
            rest += chunk
        body = rest[:content_len].decode("utf-8", errors="replace")
        parsed = urllib.parse.parse_qs(body, keep_blank_values=False)
        name = parsed.get("name", [""])[0]
        value_raw = parsed.get("value", [""])[0]
        kind = parsed.get("kind", [""])[0]
        if name.startswith("sightline_") and value_raw.isdigit() and kind in ("gauge", "counter"):
            with self._lock:
                self.samples.append({"name": name, "value": int(value_raw), "kind": kind})
            resp_body = b"ok"
            status = b"200 OK"
        else:
            resp_body = b"bad request"
            status = b"400 Bad Request"
        resp = (
            b"HTTP/1.1 "
            + status
            + b"\r\nContent-Type: text/plain\r\nContent-Length: "
            + str(len(resp_body)).encode("ascii")
            + b"\r\nConnection: close\r\n\r\n"
            + resp_body
        )
        conn.sendall(resp)


def run_live_telemetry_check(
    binary: Path,
    repo_root: Path,
    fixtures: dict[str, Any],
    work_dir: Path,
) -> dict[str, Any]:
    sock_dir = Path(tempfile.mkdtemp(prefix="sltel-", dir="/tmp"))
    os.chmod(sock_dir, 0o700)
    sock_path = sock_dir / "t.sock"
    collector = TelltaleCaptureServer(sock_path)
    collector.start()
    try:
        tel_args = ["--telltale-uds", str(sock_path)]
        idx_db = work_dir / "tel_index.db"
        remove_db_files(idx_db)
        run_index_sample(binary, repo_root, idx_db, tel_args)

        rc, _, stderr, _, _ = run_with_rss(
            [
                str(binary), *tel_args, "capsule",
                "--repo", str(repo_root), "--db", str(idx_db),
                "--own", "src/main.blood", "--task-id", "14",
            ]
        )
        if rc != 0:
            raise RuntimeError(f"telemetry capsule failed: {stderr}")

        bench_contract_case(
            binary, fixtures["before_dir"], fixtures["clean_after_dir"],
            work_dir / "tel_clean.db", tel_args, 0, fixtures["clean_diff"],
        )
        bench_contract_case(
            binary, fixtures["before_dir"], fixtures["viol_after_dir"],
            work_dir / "tel_viol.db", tel_args, 1, fixtures["violation_diff"],
        )
        samples = list(collector.samples)
    finally:
        collector.stop()
        shutil.rmtree(sock_dir, ignore_errors=True)

    names_seen = sorted({s["name"] for s in samples})
    missing = [m for m in EXPECTED_METRICS if m not in names_seen]
    return {
        "socket_mode_dir": "0700",
        "socket_mode_file": "0600",
        "samples_received": len(samples),
        "metrics_seen": names_seen,
        "missing_metrics": missing,
        "samples": samples,
    }


def detect_default_repos(repo_root: Path) -> list[tuple[str, str, Path, str]]:
    repos: list[tuple[str, str, Path, str]] = [
        ("blood", "Blood", repo_root, "sightline (.)"),
    ]
    go_res = subprocess.run(["go", "env", "GOROOT"], capture_output=True, text=True, check=False)
    if go_res.returncode == 0 and go_res.stdout.strip():
        go_dir = Path(go_res.stdout.strip()) / "src" / "net" / "http"
        if go_dir.is_dir():
            repos.append(("go", "Go", go_dir, "Go stdlib net/http"))
    npm_res = subprocess.run(["npm", "root", "-g"], capture_output=True, text=True, check=False)
    if npm_res.returncode == 0 and npm_res.stdout.strip():
        npm_dir = Path(npm_res.stdout.strip()) / "npm" / "lib"
        if npm_dir.is_dir():
            repos.append(("ts_js", "TS/JS", npm_dir, "npm/lib (global JS)"))
    py_dir = Path(sysconfig.get_path("stdlib")) / "asyncio"
    if py_dir.is_dir():
        repos.append(("python", "Python", py_dir, "Python stdlib asyncio"))
    return repos


def audit_binary(binary: Path) -> dict[str, Any]:
    size_bytes = binary.stat().st_size
    info: dict[str, Any] = {
        "path": str(binary),
        "size_bytes": size_bytes,
        "size_mib": round(size_bytes / (1024 * 1024), 3),
        "under_5_mb_decimal": size_bytes < 5_000_000,
        "under_5_mib_binary": size_bytes < 5 * 1024 * 1024,
        "sections": {},
        "dynamic_libs": [],
    }
    if sys.platform == "darwin":
        sz = subprocess.run(["size", "-m", str(binary)], capture_output=True, text=True, check=False)
        if sz.returncode == 0:
            for line in sz.stdout.splitlines():
                stripped = line.strip()
                if stripped.startswith("Section __"):
                    parts = stripped.split(":")
                    if len(parts) == 2:
                        info["sections"][parts[0].replace("Section ", "")] = int(parts[1].strip().split()[0])
        ot = subprocess.run(["otool", "-L", str(binary)], capture_output=True, text=True, check=False)
        if ot.returncode == 0:
            info["dynamic_libs"] = [ln.strip() for ln in ot.stdout.splitlines()[1:] if ln.strip()]
    return info


def main() -> int:
    parser = argparse.ArgumentParser(description="Sightline reproducible benchmark suite")
    parser.add_argument("--bin", required=True, type=Path, help="Path to compiled sightline binary")
    parser.add_argument("--repo-root", type=Path, default=Path.cwd(), help="Sightline repository root")
    parser.add_argument("--blood-repo", type=Path, help="Override Blood benchmark repo")
    parser.add_argument("--go-repo", type=Path, help="Override Go benchmark repo")
    parser.add_argument("--ts-repo", type=Path, help="Override TS/JS benchmark repo")
    parser.add_argument("--py-repo", type=Path, help="Override Python benchmark repo")
    parser.add_argument("--cold-runs", type=int, default=3)
    parser.add_argument("--warm-runs", type=int, default=5)
    parser.add_argument("--json-out", type=Path, help="Write full benchmark JSON report here")
    args = parser.parse_args()

    binary = args.bin.resolve()
    repo_root = args.repo_root.resolve()
    if not binary.is_file():
        print(f"error: binary not found: {binary}", file=sys.stderr)
        return 2

    overrides = {
        "blood": args.blood_repo,
        "go": args.go_repo,
        "ts_js": args.ts_repo,
        "python": args.py_repo,
    }
    repos: list[tuple[str, str, Path, str]] = []
    for label, lang, default_path, display in detect_default_repos(repo_root):
        chosen = overrides.get(label)
        if chosen:
            repos.append((label, lang, chosen.resolve(), chosen.name))
        else:
            repos.append((label, lang, default_path, display))

    with tempfile.TemporaryDirectory(prefix="sightline-bench-") as tmp:
        work_dir = Path(tmp)
        repo_results = [
            bench_repo(binary, label, lang, path, display, work_dir, args.cold_runs, args.warm_runs)
            for label, lang, path, display in repos
        ]

        idx_db = work_dir / "blood.db"
        cap_rc, cap_out, cap_err, cap_ms, cap_rss = run_with_rss(
            [
                str(binary), "--no-telltale", "capsule",
                "--repo", str(repo_root), "--db", str(idx_db),
                "--own", "src/main.blood", "--task-id", "14",
            ]
        )
        if cap_rc != 0:
            raise RuntimeError(f"capsule failed: {cap_err}")
        cap_payload = parse_json_output(cap_out)

        tst_rc, tst_out, tst_err, tst_ms, tst_rss = run_with_rss(
            [
                str(binary), "--no-telltale", "tests",
                "--repo", str(repo_root), "--db", str(idx_db),
                "--seed", "src/analysis/closure.blood",
            ]
        )
        if tst_rc != 0:
            raise RuntimeError(f"tests failed: {tst_err}")
        tst_payload = parse_json_output(tst_out)

        fixtures = prepare_contract_snapshots(repo_root, work_dir / "contract_fx")
        contract_clean = bench_contract_case(
            binary, fixtures["before_dir"], fixtures["clean_after_dir"],
            work_dir / "contract_clean.db", ["--no-telltale"], 0, fixtures["clean_diff"],
        )
        contract_viol = bench_contract_case(
            binary, fixtures["before_dir"], fixtures["viol_after_dir"],
            work_dir / "contract_viol.db", ["--no-telltale"], 1, fixtures["violation_diff"],
        )
        telemetry = run_live_telemetry_check(binary, repo_root, fixtures, work_dir)

    report = {
        "host": {
            "platform": platform.platform(),
            "machine": platform.machine(),
            "python": platform.python_version(),
        },
        "binary": audit_binary(binary),
        "repos": [asdict(r) for r in repo_results],
        "capsule": {
            "wall_ms": round(cap_ms, 2),
            "peak_rss_mib": round(cap_rss / (1024 * 1024), 2),
            "serialised_bytes": int(cap_payload.get("serialised_bytes", 0)),
            "truncated": bool(cap_payload.get("truncated", False)),
        },
        "tests_closure": {
            "wall_ms": round(tst_ms, 2),
            "peak_rss_mib": round(tst_rss / (1024 * 1024), 2),
            "test_files_count": len(tst_payload.get("test_files", [])),
            "tests_count": len(tst_payload.get("tests", [])),
        },
        "contract": {
            "clean": contract_clean,
            "violation": contract_viol,
        },
        "telemetry": telemetry,
    }

    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print(json.dumps(report, indent=2))
    return 0 if not telemetry["missing_metrics"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
