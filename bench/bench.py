#!/usr/bin/env python3
"""Measure BloodCode against ripgrep and a pure-Python scanner on the Blood source tree.

Corpus: /home/tarun/work/blood/{std,pkg,apps,compiler} materialized as a hard-link view with the
same skip rules BloodCode uses (binary extensions skipped, NUL sniff in the first 8 KiB, files
<= 2 MB). Python counts the files and bytes of that view, and all three engines run over that
exact directory.

    ~/.hermes/cache/scratch/bench-venv/bin/python bench/bench.py

Writes bench/results.json and prints a markdown table. Medians over 3 runs.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BENCH = ROOT / "bench"
DEFAULT_SOURCE = Path("/home/tarun/work/blood")
SOURCE_DIRS = ["std", "pkg", "apps", "compiler"]
CANONICAL = Path("/home/tarun/.hermes/cache/scratch/blood-bench-canonical")
RG = "/usr/bin/rg"

SKIP_DIRS = {".git", "node_modules", "target", ".blood", "__pycache__", ".hg", ".svn"}
BINARY_EXT = {
    "png", "jpg", "jpeg", "gif", "ico", "webp", "icns", "pdf", "zip", "tar", "gz", "tgz",
    "bz2", "xz", "lz4", "zst", "so", "a", "o", "bin", "exe", "dll", "dylib", "wasm",
    "class", "jar", "woff", "woff2", "ttf", "otf", "eot", "ttc", "mp3", "mp4", "wav",
    "ogg", "webm", "flac", "mov", "avi", "bcidx", "sqlite", "db", "pyc", "bls", "gguf",
}
MAX_FILE_BYTES = 2_000_000


def median(xs):
    return statistics.median(xs)


def host_info() -> dict:
    cpu = "unknown"
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                cpu = line.split(":", 1)[1].strip()
                break
    except OSError:
        pass
    mem_gb = None
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemTotal:"):
                mem_gb = round(int(line.split()[1]) / 1024 / 1024, 1)
                break
    except OSError:
        pass
    def tool_version(cmd):
        try:
            return subprocess.run(cmd, capture_output=True, text=True).stdout.strip().splitlines()[0]
        except Exception:
            return "unknown"
    return {
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cpu": cpu,
        "cores": os.cpu_count(),
        "mem_gb": mem_gb,
        "python": platform.python_version(),
        "blood": tool_version(["blood", "--version"]),
        "rg": tool_version([RG, "--version"]),
        "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def materialize(src: Path, dst: Path) -> None:
    """Hard-link view of the four source dirs, applying BloodCode's skip rules."""
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True)
    linked = 0
    for top in SOURCE_DIRS:
        base = src / top
        if not base.exists():
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            rel_dir = os.path.relpath(dirpath, src)
            out_dir = dst / rel_dir
            out_dir.mkdir(parents=True, exist_ok=True)
            for name in filenames:
                rel = os.path.join(rel_dir, name).replace(os.sep, "/")
                ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
                if ext in BINARY_EXT:
                    continue
                full = os.path.join(dirpath, name)
                try:
                    if os.path.islink(full) or not os.path.isfile(full):
                        continue
                    if os.path.getsize(full) > MAX_FILE_BYTES:
                        continue
                    with open(full, "rb") as fh:
                        if b"\x00" in fh.read(8192):
                            continue
                    target = out_dir / name
                    try:
                        os.link(full, target)
                    except OSError:
                        shutil.copy2(full, target)
                    linked += 1
                except OSError:
                    continue
    print(f"corpus view: {linked} files hard-linked into {dst}", flush=True)


def canonical_stats(corpus: Path) -> tuple[int, int]:
    n = 0
    total = 0
    for dirpath, _dirnames, filenames in os.walk(corpus):
        for name in filenames:
            p = os.path.join(dirpath, name)
            if os.path.isfile(p) and not os.path.islink(p):
                n += 1
                total += os.path.getsize(p)
    return n, total


def read_queries(path: Path) -> list[str]:
    return [line.strip() for line in path.read_text().splitlines() if line.strip()]


def run_blood(binary: Path, corpus: Path, runs: int) -> list[dict]:
    out = []
    for r in range(runs):
        t0 = time.perf_counter()
        proc = subprocess.run(
            [str(binary), "bench", str(corpus), "--reps", "1"],
            capture_output=True, text=True, check=True,
        )
        wall = time.perf_counter() - t0
        data = json.loads(proc.stdout)
        data["wall_s"] = wall
        out.append(data)
        print(f"  blood run {r + 1}/{runs}: index {data['index_ns'] / 1e9:.2f}s, {data['index_bytes'] / 1048576:.1f} MiB", flush=True)
    return out


def run_rg(corpus: Path, queries: list[str], runs: int) -> list[dict]:
    # one warm-up so page cache is warm for every engine
    subprocess.run([RG, "-l", "-i", "-F", "-a", "--no-ignore", "--no-messages", queries[0], "."],
                   cwd=corpus, capture_output=True)
    per_q = {q: {"times": [], "files": 0} for q in queries}
    for r in range(runs):
        for q in queries:
            t0 = time.perf_counter_ns()
            proc = subprocess.run(
                [RG, "-l", "-i", "-F", "-a", "--no-ignore", "--no-messages", q, "."],
                cwd=corpus, capture_output=True, text=True,
            )
            dt = time.perf_counter_ns() - t0
            files = len([l for l in proc.stdout.splitlines() if l.strip()])
            per_q[q]["times"].append(dt)
            per_q[q]["files"] = files
        print(f"  rg run {r + 1}/{runs} done", flush=True)
    out = []
    for q in queries:
        ts = sorted(per_q[q]["times"])
        out.append({
            "query": q,
            "files": per_q[q]["files"],
            "p50_ns_median": int(median(ts)),
            "p95_ns_median": ts[min(len(ts) - 1, (len(ts) * 95) // 100)],
            "runs_ns": per_q[q]["times"],
        })
    return out


def run_python(corpus: Path, queries_file: Path, runs: int, reps: int) -> list[dict]:
    out = []
    for r in range(runs):
        proc = subprocess.run(
            [sys.executable, str(BENCH / "baseline.py"), str(corpus), "--queries", str(queries_file), "--reps", str(reps)],
            capture_output=True, text=True, check=True,
        )
        data = json.loads(proc.stdout)
        out.append(data)
        print(f"  python run {r + 1}/{runs}: load {data['load_ns'] / 1e9:.2f}s", flush=True)
    return out


def fmt_ms(ns: float) -> str:
    ms = ns / 1e6
    if ms < 1:
        return f"{ms:.3f}"
    if ms < 100:
        return f"{ms:.2f}"
    return f"{ms:.0f}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", default=str(ROOT / "bloodcode"))
    ap.add_argument("--source", default=str(DEFAULT_SOURCE))
    ap.add_argument("--corpus", default=str(CANONICAL))
    ap.add_argument("--queries", default=str(BENCH / "queries.txt"))
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--py-reps", type=int, default=9)
    ap.add_argument("--out", default=str(BENCH / "results.json"))
    ap.add_argument("--no-materialize", action="store_true")
    args = ap.parse_args()

    binary = Path(args.bin)
    if not binary.exists():
        print(f"missing Blood binary {binary}; run `blood build bloodcode.main -o bloodcode`", file=sys.stderr)
        return 1
    corpus = Path(args.corpus)
    if not args.no_materialize:
        materialize(Path(args.source), corpus)
    if not corpus.exists():
        print(f"corpus not found: {corpus}", file=sys.stderr)
        return 1
    queries_file = Path(args.queries)
    queries = read_queries(queries_file)
    nfiles, nbytes = canonical_stats(corpus)
    print(f"corpus: {nfiles} files, {nbytes} bytes; {len(queries)} queries; runs={args.runs}", flush=True)

    print("Blood:", flush=True)
    blood_runs = run_blood(binary, corpus, args.runs)
    print("ripgrep:", flush=True)
    rg_runs = run_rg(corpus, queries, args.runs)
    print("Python baseline:", flush=True)
    py_runs = run_python(corpus, queries_file, args.runs, args.py_reps)

    # ---- aggregate Blood
    def qmap(run):
        return {q["query"]: q for q in run["queries"]}
    maps = [qmap(r) for r in blood_runs]
    blood_qs = []
    for q in queries:
        rows = [m[q] for m in maps]
        blood_qs.append({
            "query": q,
            "files": rows[0]["files"],
            "hits": rows[0]["hits"],
            "candidates": rows[0]["candidates"],
            "p50_ns_median": int(median([r["p50_ns"] for r in rows])),
            "p95_ns_median": int(median([r["p95_ns"] for r in rows])),
            "cold_ns_median": int(median([r["cold_ns"] for r in rows])),
        })
    blood = {
        "binary": str(binary),
        "build_runs": args.runs,
        "index_ns_median": int(median([r["index_ns"] for r in blood_runs])),
        "index_bytes": int(blood_runs[0]["index_bytes"]),
        "trigrams": blood_runs[0]["trigrams"],
        "postings": blood_runs[0]["postings"],
        "symbols": blood_runs[0]["symbols"],
        "edges": blood_runs[0]["edges"],
        "queries": blood_qs,
    }
    py_qmap = {q["query"]: q for q in py_runs[0]["queries"]}
    if args.runs > 1:
        py_med = {}
        for q in queries:
            p50s = [next(x for x in r["queries"] if x["query"] == q)["p50_ns"] for r in py_runs]
            p95s = [next(x for x in r["queries"] if x["query"] == q)["p95_ns"] for r in py_runs]
            py_med[q] = {"p50_ns_median": int(median(p50s)), "p95_ns_median": int(median(p95s))}
        py_qs = [{
            "query": q,
            "files": py_qmap[q]["files"],
            "hits": py_qmap[q]["hits"],
            "p50_ns_median": py_med[q]["p50_ns_median"],
            "p95_ns_median": py_med[q]["p95_ns_median"],
        } for q in queries]
    else:
        py_qs = [{
            "query": q,
            "files": py_qmap[q]["files"],
            "hits": py_qmap[q]["hits"],
            "p50_ns_median": py_qmap[q]["p50_ns"],
            "p95_ns_median": py_qmap[q]["p95_ns"],
        } for q in queries]
    python = {
        "script": "bench/baseline.py",
        "algorithm": "preloaded lowercased bytes, linear bytes.count scan per query (no index)",
        "load_ns_median": int(median([r["load_ns"] for r in py_runs])),
        "queries": py_qs,
    }

    # ---- correctness: matched file count must agree across the three engines
    mismatches = []
    for i, q in enumerate(queries):
        b = blood_qs[i]["files"]
        r = rg_runs[i]["files"]
        p = py_qs[i]["files"]
        if not (b == r == p):
            mismatches.append({"query": q, "blood": b, "rg": r, "python": p})

    results = {
        "host": host_info(),
        "corpus": {
            "source": [str(Path(args.source) / d) for d in SOURCE_DIRS],
            "view": str(corpus),
            "files": nfiles,
            "bytes": nbytes,
            "skip_rules": "skip .git/node_modules/target/.blood/__pycache__, binary extensions, NUL in first 8 KiB, files > 2 MB",
        },
        "queries": queries,
        "blood": blood,
        "rg": {
            "cmd": f"{RG} -l -i -F -a --no-ignore --no-messages <query> .",
            "note": "no persistent index; each query scans the corpus",
            "queries": rg_runs,
        },
        "python": python,
        "correctness": {"ok": len(mismatches) == 0, "mismatches": mismatches},
        "methodology": {
            "runs": args.runs,
            "blood": "median over runs of the binary's own index build; per-query p50/p95 are medians of 9 in-process warm reps (candidate texts preloaded); cold is one end-to-end run reading candidate files",
            "rg": "median wall time over runs of one rg process per query, page cache warm",
            "python": "median over runs; each run loads files once then times 9 scans per query",
        },
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    Path(args.out).write_text(json.dumps(results, indent=2) + "\n")

    # ---- markdown table
    rg_qs = rg_runs
    print()
    print("| query | matched files | Blood cold p50 (ms) | Blood warm p50 (ms) | Blood p95 (ms) | rg p50 (ms) | Python p50 (ms) | faster than Python |")
    print("|---|---:|---:|---:|---:|---:|---:|---:|")
    for i, q in enumerate(queries):
        b = blood_qs[i]
        r = rg_qs[i]
        p = py_qs[i]
        print(f"| `{q}` | {b['files']} | {fmt_ms(b['cold_ns_median'])} | {fmt_ms(b['p50_ns_median'])} | "
              f"{fmt_ms(b['p95_ns_median'])} | {fmt_ms(r['p50_ns_median'])} | {fmt_ms(p['p50_ns_median'])} | "
              f"{p['p50_ns_median'] / max(1, b['p50_ns_median']):.1f}x |")
    print()
    print(f"Blood index: {blood['index_ns_median'] / 1e9:.2f} s median for {nfiles} files / {nbytes / 1048576:.1f} MiB "
          f"-> {blood['index_bytes'] / 1048576:.1f} MiB index ({blood['trigrams']} trigrams, {blood['postings']} postings, {blood['symbols']} symbols)")
    print(f"rg: no index build; median per-query scan {fmt_ms(median([q['p50_ns_median'] for q in rg_qs]))} ms")
    print(f"Python scanner: load {python['load_ns_median'] / 1e9:.2f} s, median per-query scan {fmt_ms(median([q['p50_ns_median'] for q in py_qs]))} ms")
    print(f"correctness: {'OK' if results['correctness']['ok'] else 'MISMATCH ' + json.dumps(mismatches)}")
    print(f"wrote {args.out}")
    return 0 if results["correctness"]["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
