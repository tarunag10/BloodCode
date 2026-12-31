# BloodCode Architecture

BloodCode is a code search and symbol index engine written in Blood 0.0.28. One native binary
holds a pure engine, a CLI and an HTTP server with an inline browser UI.

## Module map

| File | Effects | Responsibility |
|---|---|---|
| `lex.blood` | none | Language detection, line index, tokenizer (idents/strings/comments), ASCII lowercase |
| `trigram.blood` | none | Trigram keys, varint gap-encoded postings, open-addressed builder, sorted table, candidate intersection |
| `symbols.blood` | none | Line-based symbol extraction per language with container tracking |
| `graph.blood` | none | Import extraction per language, path-suffix table, relative resolution, edges |
| `query.blood` | none | Query parser, glob/file matching, regex wrapper (`pkg/regex`), query AST |
| `index.blood` | none | `IndexBuilder` → `CodeIndex`: metadata, symbols, graph, trigram table; search evaluation + ranking; binary encode/decode |
| `fsio.blood` | `Fs` | File walker, NUL sniffing, lossy reads, index load/save, seeding; `run_search` = prune → read candidates → evaluate |
| `main.blood` | `Host` | CLI: `index`, `search`, `symbols`, `refs`, `graph`, `stats`, `bench`, `serve` |
| `server.blood` | `http.App` + `Fs` | JSON API + UI routes, path safety, reindex, shared index behind `Mutex` |
| `web_ui.blood` | none | `INDEX_HTML`: dark UI (search box, lang/mode filters, grouped hits, preview, outline, stats) |
| `engine_tests.blood`, `server_tests.blood` | — | VM engine tests, native HTTP tests (`http.call`) |

The engine modules (`lex`, `trigram`, `symbols`, `graph`, `query`, `index`) have no effects and no
I/O. `blood test --engine vm` runs all engine tests; `blood test --engine native` adds the HTTP
tests. Files are opened only in `fsio.blood`.

## Data model (`CodeIndex`)

```text
files     Vec<FileMeta>     path, size, lang, lines, mtime
fsyms     Vec<FileSymbols>  one block per file id: name, kind, line, container
edges     Vec<Edge>         from, to, kind (namespace/use/mod/import/from/require/include)
trigrams  TrigramTable      sorted Vec<TrigramEntry { key: u32, postings: varint bytes }>
root      str               corpus root for reading candidate files
index_bytes / index_ns      sizes/timings recorded by the CLI or server
```

### Trigram index

- Keys are 3-byte windows packed as `(a<<16)|(b<<8)|c` from the **ASCII-lowercased** text, so
  queries are case-insensitive by construction.
- The builder is an open-addressed hash table (load factor 0.7, rehash only moves `u32` keys and
  head links). Postings are an intrusive linked list over two flat `Vec<u32>` arrays
  (`node_file`, `node_next`), so rehashing never moves a per-trigram allocation.
- Per-file dedupe uses a 2 MiB bitset (`1 << 24` bits) cleared for the touched keys after each
  file. This removed the per-file sort: indexing 241 MB dropped from 61 s to ~16-22 s.
- `finish()` walks each chain (descending file ids), reverses into ascending ids, gap-encodes them
  as LEB128 varints (`first = id`, then `id - prev`), and sorts entries by key. With 6,805 files
  most gaps fit in one byte: 20.4M postings in a 35.7 MB index.
- `TrigramTable.candidates(lowered_literal, total)` collects the distinct trigram keys of the
  literal, fetches each posting list, sorts lists by length, and intersects. A literal shorter
  than 3 bytes cannot be pruned and returns every file id. Any missing trigram returns no
  candidates.

### Query evaluation

`candidate_files(q)` is the I/O gate: intersect trigram candidate sets for positive
`term`/`phrase`/`ref`/`sym`/`def` clauses and the longest literal run of `re:` patterns, then apply
static metadata filters (`lang:`, `path:`, `file:` glob on basename or path, `sym:`/`def:` via the
symbol table, negated variants). Only those files are read.

`search_loaded(q)` evaluates every clause on each loaded file: positive clauses must hold,
negated ones must not. Lowercased text and the `LineIndex` are built lazily once per candidate
file. Hit extraction:

- `sym:`/`def:` produce one `symbol` hit per matching definition (score 100 exact name, 80
  container, 70 impl target); column is the position of the symbol's first token in the line.
- `term`/`phrase` produce a `text` hit per occurrence (score 10, byte column), matched on the
  lowercased projection (offsets are 1:1 because ASCII lowering preserves byte length).
- `ref:` produces a `text` hit per boundary-delimited identifier occurrence (score 20).
- `re:` produces a `text` hit per match (score 15) via `pkg/regex` (`regex.find_at` loop).
- A query with only file filters yields one hit at line 1 so `lang:`/`path:` queries list files.

Hits are sorted by score desc, path segment count asc, path asc, line asc, col asc; duplicates
(path, line, col, kind) are dropped; `limit` truncates after counting `total_hits`.

### Symbols

`extract_symbols` is line-based for speed: strip visibility/modifiers, dispatch on language, and
track containers with a brace-depth stack (C-like) or an indent stack (Python). Kinds:

- Blood: `fn`, `struct`, `enum`, `trait`, `impl` (`Trait for Type`), `service`, `layer`, `const`,
  `type`, `test` (quoted name), `namespace`.
- Rust: `fn`, `struct`, `enum`, `trait`, `impl`, `mod`, `type`, `const`, `macro`, `const fn`.
- Go: `func` (including receiver methods), `type`.
- Python: `def`, `async def`, `class`.
- JS/TS: `function`, `class`, `interface`, `enum`, `type`, `namespace`, `const x = (...) =>`.
- C: `struct`, `enum`, `typedef`, one-line `type name(...) {`.
- Markdown: ATX headings; TOML: `[section]`.

### Import graph

`extract_imports` reads namespaces/uses/mods/imports/requires/includes line-wise. Resolution uses
a sorted suffix table of every path suffix (`std/text.blood`, `text.blood`, ...) built once in
`resolve_edges`; lookups are binary searches. Blood `namespace a.b` → `a/b.blood`; Rust `mod` is
relative (`dir/name.rs`, `dir/name/mod.rs`) and `use` tries longest path suffixes; Python
`from a.b` → `a/b.py` / `a/b/__init__.py` (relative dots joined to the file dir); JS/TS relative
specs are normalized (`./x`, `../y`) and probed with `.js/.ts/.tsx/.jsx/index.*`; C includes try
relative then suffix; Go resolves a directory prefix to its first file. Edges are deduplicated and
sorted, self-edges dropped.

### Persistence

One binary file (`BCIX`, version 1): magic, version, root, total postings, file table, trigram
table with length-prefixed varint postings, per-file symbol blocks, edges. Integers are
little-endian via `std.bytes.Bytes`; strings are `u32` length-prefixed. Decoding validates bounds
and cardinalities and returns `None` on any truncation or corrupt header. `write_atomic` is used
by the CLI and server.

## HTTP layer

`App(data_path, root)` builds or loads the index in `init_state` at layer creation, then shares it
behind `Shared<Mutex<CodeIndex>>`. `GET /api/search` holds the mutex while pruning, reading
candidate files and evaluating, so a concurrent `POST /api/reindex` cannot interleave with a
search. Reindex swaps the contents in place (`replace_with`) and persists when `data_path` is set.

Path safety (`is_safe_rel_path`): non-empty, <= 1024 bytes, no leading `/`, no `..` segment, no
backslash, no NUL; the file must exist in the index (an allow-list), so symlink escapes are not
reachable. `/api/file?context=N` returns N lines around the requested line (numbered `N: text`).
