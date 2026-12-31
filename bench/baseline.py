#!/usr/bin/env python3
"""Pure-stdlib Python reference scanner for the BloodCode benchmark.

It implements the honest no-index baseline: walk the corpus with the same skip rules as
BloodCode, load every indexable file once (lowercased bytes kept in memory), then answer each
literal query by scanning all files. There is no index and no pruning, so query time scales with
the whole corpus.

Usage:
    python3 bench/baseline.py <corpus> [--queries FILE] [--reps 9]

Prints one JSON object:
    {"root","files","bytes","load_ns","reps","queries":[{"query","files","hits","p50_ns","p95_ns"}]}
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time

SKIP_DIRS = {".git", "node_modules", "target", ".blood", "__pycache__", ".hg", ".svn"}
BINARY_EXT = {
    "png", "jpg", "jpeg", "gif", "ico", "webp", "icns", "pdf", "zip", "tar", "gz", "tgz",
    "bz2", "xz", "lz4", "zst", "so", "a", "o", "bin", "exe", "dll", "dylib", "wasm",
    "class", "jar", "woff", "woff2", "ttf", "otf", "eot", "ttc", "mp3", "mp4", "wav",
    "ogg", "webm", "flac", "mov", "avi", "bcidx", "sqlite", "db", "pyc", "bls", "gguf",
}
MAX_FILE_BYTES = 2_000_000


def walk(root: str) -> list[str]:
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        rel_dir = os.path.relpath(dirpath, root)
        for name in sorted(filenames):
            p = os.path.join(dirpath, name)
            if not os.path.isfile(p) or os.path.islink(p):
                continue
            rel = name if rel_dir == "." else os.path.join(rel_dir, name)
            out.append(rel.replace(os.sep, "/"))
    out.sort()
    return out


def load(root: str) -> tuple[list[tuple[str, bytes]], int, int, int]:
    t0 = time.perf_counter_ns()
    docs = []
    nbytes = 0
    skipped = 0
    for rel in walk(root):
        ext = rel.rsplit(".", 1)[-1].lower() if "." in rel.rsplit("/", 1)[-1] else ""
        if ext in BINARY_EXT:
            skipped += 1
            continue
        full = os.path.join(root, rel)
        try:
            with open(full, "rb") as fh:
                data = fh.read()
        except OSError:
            skipped += 1
            continue
        if len(data) > MAX_FILE_BYTES or b"\x00" in data[:8192]:
            skipped += 1
            continue
        docs.append((rel, data.lower()))
        nbytes += len(data)
    load_ns = time.perf_counter_ns() - t0
    return docs, nbytes, load_ns, skipped


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("corpus")
    ap.add_argument("--queries", default=os.path.join(os.path.dirname(__file__), "queries.txt"))
    ap.add_argument("--reps", type=int, default=9)
    args = ap.parse_args()

    with open(args.queries) as fh:
        queries = [line.strip() for line in fh if line.strip()]

    docs, nbytes, load_ns, skipped = load(args.corpus)
    results = []
    for q in queries:
        needle = q.lower().encode()
        samples = []
        files = hits = 0
        for _ in range(max(1, args.reps)):
            t0 = time.perf_counter_ns()
            files = 0
            hits = 0
            for _rel, data in docs:
                c = data.count(needle)
                if c:
                    files += 1
                    hits += c
            samples.append(time.perf_counter_ns() - t0)
        samples.sort()
        n = len(samples)
        p50 = samples[(n - 1) // 2]
        p95 = samples[min(n - 1, (n * 95) // 100)]
        results.append({"query": q, "files": files, "hits": hits, "p50_ns": p50, "p95_ns": p95})

    print(json.dumps({
        "root": os.path.abspath(args.corpus),
        "files": len(docs),
        "bytes": nbytes,
        "skipped": skipped,
        "load_ns": load_ns,
        "reps": args.reps,
        "queries": results,
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
