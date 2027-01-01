# BloodCode

A code search and symbol index engine written in Blood 0.0.28: one native binary with a pure
engine (language-aware tokenizer, trigram index with gap-encoded postings, symbol extraction,
import graph, small query language, binary index persistence), a CLI, an HTTP JSON API, and a
dark browser UI with grouped results, file preview and symbol outline. It is built to answer
"where is this literal, and where is this symbol defined?" over a source tree — and to be
honestly measured against `ripgrep` and a pure-Python scanner on the Blood language's own
241 MB source tree.

## Status

Works end to end on this host (Linux x86_64, Blood 0.0.28):

- **Engine (pure, no effects)** — `lex.blood`, `trigram.blood`, `symbols.blood`, `graph.blood`,
  `query.blood`, `index.blood`. `blood test --engine vm`: 36/36 tests pass.
- **CLI** — `index`, `search`, `symbols`, `refs`, `graph`, `stats`, `bench`, `serve`, `help`.
  Indexes 688 files / 26 MB of `blood/std` in ~1.2 s into a 4.6 MB index; 6,805 files / 241 MB
  of `blood/{std,pkg,apps,compiler}` in ~14–16 s into a 34 MB index (260,620 symbols, 171,697
  trigrams, 20.4 M postings).
- **HTTP API + UI** — `bloodcode serve --port 8115`; routes for search, file preview, symbols,
  graph, stats, reindex, health; `GET /` serves the inline dark UI (no CDN, no build step).
  `blood test --engine native`: 44/44 tests pass (including 8 HTTP tests via `http.call`).
- **Benchmark** — `bench/bench.py` (3 runs, medians) compares BloodCode, `rg` and
  `bench/baseline.py` on the same corpus and 10 literal queries; matched-file counts agree for
  all 10 (`correctness.ok = true`). `bench/results.json` is committed.
- **Persistence** — single binary file `BCIX` v1 (header, file table, trigram table, postings,
  symbols, graph); round-trip and truncation tests pass; `write_atomic` on save.

Partial / caveats (details in "Not done yet"):

- Query matching is **ASCII case-insensitive** (lowercase projection of content and literal);
  non-ASCII case folding is not implemented.
- Import graph edges come from explicit `namespace`/`use`/`mod`/`import`/`from`/`require`/
  `#include` lines. Only 1,593 edges resolve on the 6,805-file corpus: most Blood `namespace`
  names (`std`, `pkg`, …) do not map to a single file. Type-reference edges are not tracked.
- Symbol extraction is line-based. C functions spanning multiple lines (return type on a
  previous line) and Rust multi-line signatures are missed; `impl X for Y` is recorded as the
  name `X for Y`.

## Quickstart

Requires Blood 0.0.28 and Clang 18.

```sh
export PATH="$HOME/.blood/bin:$PATH"
export BLOOD_CC=$HOME/.local/clang18/bin/clang

blood pkg lock && blood pkg fetch     # deps: http, tls, regex
blood check
blood test --engine vm                # pure engine tests (36)
blood test --engine native            # + HTTP tests (44 total)
blood build bloodcode.main -o bloodcode

# index a tree (relative paths are stored; the data file is a single binary blob)
./bloodcode index tests/corpus --data data/bloodcode.bcidx
./bloodcode index ${BLOOD_SRC:-blood-src}/std --data data/bloodcode.bcidx

# search: human output is path:line:col: text
./bloodcode search 'sym:index_doc' --data data/bloodcode.bcidx --limit 3
./bloodcode search 'lang:blood "pub fn" not:test' --data data/bloodcode.bcidx --json
./bloodcode search 're:fn\s+\w+' --data data/bloodcode.bcidx

./bloodcode symbols text.blood --data data/bloodcode.bcidx
./bloodcode refs index_doc --data data/bloodcode.bcidx
./bloodcode graph src/main.blood --data data/bloodcode.bcidx
./bloodcode stats --data data/bloodcode.bcidx

./bloodcode bench /path/to/corpus --reps 3      # JSON on stdout
./bloodcode serve --port 8115 --data data/bloodcode.bcidx --root ${BLOOD_SRC:-blood-src}/std
```

Default data path is `data/bloodcode.bcidx`; default root is `blood-src/std` (override with `--root` or set `BLOOD_SRC` to a checkout of anomalyco/blood and use `$BLOOD_SRC/std`).
On `serve` with no data file, the index is seeded from `--root` and saved. `--data` is optional
once the default file exists. Exit codes: 0 ok, 1 runtime error (message on stderr), 2 usage.

## Query language

Clauses are ANDed; unknown `key:value` text is treated as a literal.

| Syntax | Meaning |
|---|---|
| `foo bar` | both literals must occur (ASCII case-insensitive) |
| `"exact phrase"` | literal phrase including spaces |
| `sym:name` / `def:name` | definitions whose extracted symbol matches `name` (exact, or either side of `impl X for Y`) |
| `ref:name` | boundary-delimited identifier occurrences |
| `lang:blood` | language filter (`blood rust go python js ts c md json toml`) |
| `path:apps/` | path prefix or substring filter |
| `file:*.blood` | glob on basename (`*`, `?`), or whole path if the pattern has `/` |
| `not:term` or `-term` | negation (works on `lang:`, `path:`, `file:`, `sym:`, literals, `ref:`) |
| `re:<pattern>` | regex via `pkg/regex`; longest literal run (≥3 bytes) is used for trigram pruning |

Ranking: symbol hits first (exact 100, container 80, impl target 70), then fewer path segments,
then path order, then line, then column. Ties are fully deterministic.

## API reference

```sh
# health
curl -s http://127.0.0.1:8115/api/health
# {"ok":true,"files":688,"version":"0.5.0"}

# search -> {"hits":[{"path","lang","line","col","text","kind":"symbol|text"}],"ms","files_scanned","candidates","total_hits"}
curl -s "http://127.0.0.1:8115/api/search?q=sym%3Astd.text.byte&limit=2"
# {"hits":[{"path":"text.blood","lang":"blood","line":28,"col":8,"text":"pub fn std.text.byte(s: str, i: u64) -> u8 = @intrinsic(\"str_byte\");","kind":"symbol"}],"ms":0.58,"files_scanned":1,"candidates":1,"total_hits":1}

curl -s "http://127.0.0.1:8115/api/search?q=lang%3Ablood+%22read_exact_at%22&limit=2"
# {"hits":[{"path":"sys/fs.blood","lang":"blood","line":1489,"col":19,"text":"pub fn std.sys.Fs.read_exact_at(fd: std.os.Fd, at: u64, len: u64) -> Vec<u8>","kind":"text"}, ...],"ms":29.91,"files_scanned":54,"candidates":54,"total_hits":11}

# file preview: text is the line (or context window "N: line" per line when context=K)
curl -s "http://127.0.0.1:8115/api/file?path=text.blood&line=28&context=1"
# {"path":"text.blood","lang":"blood","text":"27: /// The byte at `i`. Traps `bounds_check` past the end.\n28: pub fn std.text.byte(s: str, i: u64) -> u8 = @intrinsic(\"str_byte\");\n29: ","line":28,"lines":3,"total_lines":1571}

curl -s "http://127.0.0.1:8115/api/file?path=..%2Fpackage.blood&line=1"   # 400 {"code":"invalid_path",...}
curl -s "http://127.0.0.1:8115/api/file?path=nope.blood&line=1"            # 404 {"code":"not_found",...}

# symbols: outline for ?path=, definitions for ?name=
curl -s "http://127.0.0.1:8115/api/symbols?path=text.blood"
# {"path":"text.blood","symbols":[{"name":"std","kind":"namespace","line":25,"container":""},{"name":"std.text.byte","kind":"fn","line":28,"container":""}, ...]}
curl -s "http://127.0.0.1:8115/api/symbols?name=std.text.len"
# [{"path":"text.blood","name":"std.text.len","kind":"fn","line":33,"container":""}]

# graph: imports and importers
curl -s "http://127.0.0.1:8115/api/graph?path=src/main.blood"
# {"path":"src/main.blood","imports":["src/engine.blood"],"importers":[],"out_degree":1,"in_degree":0}

# stats, reindex (rebuilds from root, swaps in place, saves), UI
curl -s "http://127.0.0.1:8115/api/stats"
# {"root":"blood-src/std","files":688,"bytes":26126939,"lines":555312,"symbols":34636,"edges":3,"trigrams":76816,"postings":2158526,"index_bytes":4622797,"index_ns":0,"langs":[...]}
curl -s -X POST http://127.0.0.1:8115/api/reindex -d "{}"
# {"files":688,"bytes":26126939,"symbols":34636,"edges":3,"index_bytes":4622797,"index_ns":1075059774,"ms":1075.059774}
curl -s http://127.0.0.1:8115/ | head -c 100   # <!doctype html> ... dark UI
```

Errors are `{"code":"...","message":"..."}`: 400 `missing_query`/`empty_query`/`invalid_query`/
`invalid_path`/`missing_param`/`invalid_json`, 404 `not_found`, 405 from the router, 200 ok.

### Web UI (`GET /`)

Single inline HTML file with dark theme: query box, language select, mode select
(text/symbol/regex), results grouped by file with `line:col`, kind badge and highlighted match
(HTML-escaped, no CDN), right pane with a numbered file preview around the hit plus the file's
symbol outline and import counts, footer with files/bytes/symbols/trigrams/index size/query ms,
and a Reindex button. `GET /?q=term` runs a query on load (`history`-less, URL-param prefill).

## Architecture

```text
                   pure engine (no effects, VM-testable)                effectful shell
  ┌────────────┐   ┌──────────────┐   ┌────────────┐   ┌────────────┐   ┌──────────────┐
  │ lex.blood  │   │ trigram.blood│   │symbols.blood│  │ graph.blood│   │ fsio.blood   │
  │ lang, lines│──▶│ keys, varint │◀──│ extract     │   │ imports,   │   │ walk, read,  │
  │ tokenize   │   │ postings,    │   │ containers  │   │ resolve,   │   │ NUL sniff,   │
  │ lower_ascii│   │ builder,     │   └─────┬──────┘   │ edges      │   │ load/save,   │
  └─────┬──────┘   │ candidates   │         │          └─────┬──────┘   │ run_search   │
        │          └──────┬───────┘         │                │          └──────┬───────┘
        ▼                 ▼                 ▼                ▼                 │
  ┌──────────────────────────────────────────────────────────────┐             │
  │ index.blood  CodeIndex { files, fsyms, edges, trigrams }     │◀────────────┤
  │ search_loaded: clauses -> hits -> rank/dedupe/limit          │             │
  │ encode/decode (BCIX v1)                                      │             │
  └────────────────────────────┬─────────────────────────────────┘             │
                               │                                               │
            ┌──────────────────┴───────────────┐                               │
            ▼                                  ▼                               ▼
  ┌──────────────────┐              ┌────────────────────┐          ┌──────────────────┐
  │ main.blood (CLI) │              │ server.blood App   │◀─────────│ query.blood AST  │
  │ index/search/    │              │ /api/* + web_ui    │          │ parse, glob, rx  │
  │ symbols/refs/    │              │ Shared<Mutex<Index>>│         └──────────────────┘
  │ graph/stats/bench│              └────────────────────┘
  │ /serve           │
  └──────────────────┘
```

Pipeline for a query: `parse_query` → `candidate_files` (intersect trigram postings of every
positive literal/`sym`/`ref`, then static filters `lang/path/file/sym`) → read only candidates
(`run_search`) → `search_loaded` (verify clauses, extract symbol/text hits, rank, dedupe, limit).
Details of the data structures, ranking, path safety and persistence format: `docs/ARCHITECTURE.md`.

## Benchmark (measured on this host)

Host: AMD EPYC Processor (with IBPB), 8 cores, 23.5 GB RAM, Linux 6.8.0-163-generic, Blood 0.0.28.

- **Corpus**: `$BLOOD_SRC/{std,pkg,apps,compiler}` materialized as a hard-link view
  with BloodCode's skip rules (no `.git`/`node_modules`/`target`/`.blood`/`__pycache__`, binary
  extensions skipped, NUL in first 8 KiB skipped, files ≤ 2 MB): **6,805 files, 241,103,408 bytes
  (229.9 MiB)**, counted by Python.
- **Queries**: the same 10 literal queries (`bench/queries.txt`) for all three engines.
- **Engines**:
  - BloodCode `./bloodcode bench <corpus> --reps 1`, run 3 times; index time is the median of
    the runs; per-query **warm p50/p95** are medians over 3 runs of 9 in-process reps on
    preloaded candidate texts; **cold** is one end-to-end run (trigram prune + read only
    candidate files + index/lower/line-index + search) — 3 runs median.
  - `ripgrep`: `/usr/bin/rg -l -i -F -a --no-ignore --no-messages <query> .` (one process per
    query, page cache warmed), 3 runs, median. `rg` has no persistent index: it scans the corpus
    every query and pays no index build.
  - Python: `bench/baseline.py` (pure stdlib, no index): loads all files once as lowercased
    bytes, then times 9 linear `bytes.count` scans per query; 3 runs, median.
- **Correctness**: matched-file counts agree for all 10 queries (`blood == rg == python`).

| query | matched files | Blood cold p50 (ms) | Blood warm p50 (ms) | Blood p95 (ms) | rg p50 (ms) | Python p50 (ms) | faster than Python |
|---|---:|---:|---:|---:|---:|---:|---:|
| `wrapping_mul` | 166 | 168 | 25.67 | 35.78 | 59.91 | 115 | 4.5x |
| `expect_err` | 22 | 200 | 24.67 | 26.57 | 61.22 | 135 | 5.5x |
| `check_cfg` | 10 | 64.26 | 9.71 | 11.32 | 58.06 | 123 | 12.7x |
| `const_eval` | 3 | 42.38 | 5.76 | 6.35 | 67.32 | 153 | 26.6x |
| `symbol_lookup` | 5 | 45.43 | 6.79 | 7.18 | 52.01 | 102 | 15.0x |
| `parse_u64` | 183 | 267 | 47.44 | 63.56 | 57.59 | 155 | 3.3x |
| `route_id` | 28 | 435 | 43.24 | 51.40 | 73.80 | 159 | 3.7x |
| `unwrap_or_else` | 6 | 19.80 | 3.17 | 3.58 | 55.34 | 124 | 39.1x |
| `io_error` | 52 | 47.32 | 11.04 | 15.09 | 73.33 | 154 | 14.0x |
| `Xxh64` | 46 | 11.89 | 4.96 | 5.28 | 48.47 | 155 | 31.3x |

**BloodCode index**: **15.65 s** median (3 builds) for 6,805 files / 229.9 MiB → **35,974,527
bytes (34.3 MiB)**: 171,697 trigrams, 20,395,940 varint postings, 260,620 symbols, 1,593 edges.
Peak RSS during indexing measured at ~288 MiB for this corpus.

Where each engine wins:

- **rg** wins 5 of 10 cold queries (no index to amortize): `wrapping_mul` (60 vs 168 ms),
  `expect_err` (61 vs 200 ms), `check_cfg` (58 vs 64 ms), `parse_u64` (58 vs 267 ms) and
  `route_id` (74 vs 435 ms). `rg` scans 230 MiB with SIMD on every query; BloodCode cold pays
  candidate file reads plus lowercasing on top of the search.
- **BloodCode cold** wins the other 5 (`const_eval`, `symbol_lookup`, `unwrap_or_else`,
  `io_error`, `Xxh64`), from 12 ms to 47 ms.
- **BloodCode warm** (index resident, candidate texts loaded) wins all 10 queries against `rg`
  on this corpus, from 3.2 ms (`unwrap_or_else`) to 47 ms (`parse_u64`), because only the 38–1,159
  trigram-candidate files are examined instead of all 6,805.
- **Python** is the slowest scanner per query (102–159 ms) and also spends ~0.96 s loading; it
  is a no-index baseline with no candidate pruning. BloodCode warm is 3.3x–39x faster.
- **Amortization**: BloodCode pays ~15.7 s to build the index once; against `rg`'s ~48–74 ms per
  query, the index pays off after roughly 15.7 s / (rg_time − blood_warm_time) ≈ 360–1,500
  queries on this corpus. For a handful of one-off queries, `rg` is the faster choice.
- **rg wins cold** because trigram pruning leaves 3–12x more candidate files than matched files
  on these queries (e.g. `route_id`: 28 matched, 1,159 candidates — its trigrams such as `ute`,
  `te_`, `_id` are common), and reading + lowercasing candidates costs more than rg's full SIMD
  scan. Candidates are validated by exact substring verification, so results are identical.

Raw numbers, per-run times and host info: `bench/results.json`. Reproduce with
`python3 bench/bench.py`.

## Not done yet

- **Non-ASCII case folding**: `lower_ascii` folds A–Z only; `É` and `é` are distinct for search.
- **Incremental reindex**: `mtime` is stored per file but unused; `index` and `POST /api/reindex`
  rebuild everything. `--jobs N` is accepted by the CLI but indexing is single-threaded.
- **Import graph completeness**: only explicit namespace/use/mod/import/from/require/include
  lines are resolved, via path-suffix matching. Blood `namespace std` (not a unique file path)
  and Go package imports (resolved to the first file under the directory) are approximate; there
  are no symbol-reference (type use) edges. `graph` on `blood/std` finds only 3 edges.
- **C symbols**: only `struct`/`enum`/`typedef` and one-line `type name(args) {` definitions; a
  return type on its own line misses the function. Multi-line Rust `fn` signatures are missed too.
- **`re:` with `not:`** (`not:re:`): not supported; a negated regex is treated as literal text.
  Regexes without a ≥3-byte literal run cannot be pruned and scan every file.
- **Tokenizer use**: `lex.blood` (identifiers/strings/comments, raw strings `r#"..."#`, triple
  quotes, escapes, UTF-8-safe spans) is unit-tested and exported, but the hot paths do not use it:
  symbols are extracted line-wise and `ref:` uses a byte-level word-boundary scan. The UI does
  not do syntax highlighting, and regex matches are not highlighted in the preview (only literal
  query terms are).
- **UI**: single-user, read-only except Reindex; no pagination beyond `limit` (UI requests 50),
  no persisted query history, no keyboard navigation.
- **`blood lint`**: 176 advisory lint items (needless clones, empty catch arms) — `blood check`
  is clean; lint is advisory and not gated.
- **Path safety**: `/api/file` rejects absolute paths and `..` segments and requires the path to
  be in the index (allow-list); symlinks inside the root are not indexed (`walk_files` skips
  them) and realpath containment is not separately checked.

## Roadmap

1. Per-file 4-gram Bloom signatures to cut the trigram candidate superset (the cold-query gap to
   `rg` on low-selectivity literals such as `route_id`).
2. Incremental index update by `(path, mtime, size)`; parallel file parsing with `std.tasks`.
3. Store lowercased projection or token positions in the index for faster verification.
4. Type-reference edges for Blood (qualified references resolved through the symbol table).
5. Case folding via `std.enc`/Unicode tables; `not:re:`; multi-line symbol signatures.
6. UI: syntax highlighting, regex match highlighting, pagination, result context expansion.

## Layout

```text
bloodcode            (build output, ignored)
lex.blood            language detection, line index, tokenizer, lowercase
trigram.blood        trigram keys, varint postings, hash builder, sorted table, candidates
symbols.blood        per-language symbol extraction + container tracking
graph.blood          imports, suffix table, resolution, edges, dependents/imports_of
query.blood          query parser, glob/file filters, regex wrapper
index.blood          IndexBuilder/CodeIndex, search evaluation, ranking, BCIX persistence
fsio.blood           file walker, NUL sniff, read/write, seed, run_search (Fs effects)
main.blood           CLI (index/search/symbols/refs/graph/stats/bench/serve)
server.blood         http.App layer: JSON API + routes; web_ui.blood holds INDEX_HTML
engine_tests.blood   query/ranking/pruning/unicode engine tests (VM)
server_tests.blood   HTTP tests over tests/corpus (native)
bench/               bench.py, baseline.py, queries.txt, results.json
tests/corpus/        bundled sample corpus (7 files) used by tests and `--root` demos
docs/ARCHITECTURE.md deep design notes
```

Measured line counts (`wc -l`): lex 440, trigram 482, symbols 612, graph 557, query 278,
index 865, fsio 258, main 429, server 383, web_ui 285, engine_tests 196, server_tests 180,
bench.py 357, baseline.py 120, ARCHITECTURE.md 118, package.blood 17 — 5,577 lines of code and
docs, plus this README (304 lines).

## Blood fleet

Part of the [BloodWorks](https://github.com/tarunag10/BloodWorks) Blood fleet — hub README, [catalog](https://github.com/tarunag10/BloodWorks/blob/main/catalog.json) and the generated [verification ledger](https://github.com/tarunag10/BloodWorks/blob/main/docs/FLEET_VERIFICATION.md).

<details>
<summary>All 30 Blood repositories</summary>

- [BloodWorks](https://github.com/tarunag10/BloodWorks) — hub: catalog, ledger, shared packages
- [Blood-AI-Switchboard](https://github.com/tarunag10/Blood-AI-Switchboard)
- [BloodAPI](https://github.com/tarunag10/BloodAPI)
- [BloodAgentOS](https://github.com/tarunag10/BloodAgentOS)
- [BloodBenchmark](https://github.com/tarunag10/BloodBenchmark)
- [BloodBrowser](https://github.com/tarunag10/BloodBrowser)
- [BloodBuild](https://github.com/tarunag10/BloodBuild)
- [BloodCache](https://github.com/tarunag10/BloodCache)
- [BloodCode](https://github.com/tarunag10/BloodCode)
- [BloodContextForge](https://github.com/tarunag10/BloodContextForge)
- [BloodContract](https://github.com/tarunag10/BloodContract)
- [BloodDB](https://github.com/tarunag10/BloodDB)
- [BloodDeploy](https://github.com/tarunag10/BloodDeploy)
- [BloodDocument](https://github.com/tarunag10/BloodDocument)
- [BloodDrive](https://github.com/tarunag10/BloodDrive)
- [BloodEvidence](https://github.com/tarunag10/BloodEvidence)
- [BloodFlow](https://github.com/tarunag10/BloodFlow)
- [BloodGit](https://github.com/tarunag10/BloodGit)
- [BloodInference](https://github.com/tarunag10/BloodInference)
- [BloodLegalLint](https://github.com/tarunag10/BloodLegalLint)
- [BloodObserve](https://github.com/tarunag10/BloodObserve)
- [BloodQueue](https://github.com/tarunag10/BloodQueue)
- [BloodReason](https://github.com/tarunag10/BloodReason)
- [BloodRegulatory](https://github.com/tarunag10/BloodRegulatory)
- [BloodResearch](https://github.com/tarunag10/BloodResearch)
- [BloodStudio](https://github.com/tarunag10/BloodStudio)
- [BloodTerminal](https://github.com/tarunag10/BloodTerminal)
- [BloodTest](https://github.com/tarunag10/BloodTest)
- [BloodTransaction](https://github.com/tarunag10/BloodTransaction)
- [BloodVector](https://github.com/tarunag10/BloodVector)

</details>

## License

MIT — see `LICENSE`.


## Landing page and Vercel deployment

`site/index.html` is a self-contained static landing page for this project (inline CSS/JS, one
`screenshot.png`, no external fonts or CDNs). `vercel.json` at the repo root points at it.

**Vercel dashboard:** import this repository → Framework Preset **Other** → Root Directory `./` →
Build Command *(leave empty)* → Output Directory `site` → Deploy. The page is served at `/`.

**Vercel CLI:**

```sh
npm i -g vercel
vercel login
vercel --prod
```

**From CI or another agent with a token** (never commit the token):

```sh
VERCEL_TOKEN="$VERCEL_TOKEN" npx vercel --prod --yes
```
