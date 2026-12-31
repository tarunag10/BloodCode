# BloodCode Architecture

## Overview

BloodCode is a native Blood kernel plus three thin hosts:

1. **JSON CLI** (`main.blood`) — stdin JSON in, stdout JSON out.
2. **File-edit CLI** (`file_edit.blood`) — reads a regular file bounded at 1 MiB, applies the supplied edits, prints the JSON response without writing back.
3. **Desktop app** (`desktop/`) — a native UI over the same domain logic with a summary panel and result preview.

The domain logic lives in `workflow.blood` and depends on BloodWorks for arithmetic helpers:

- `bloodworks.valid_span(offset, removed, length)` — checks `offset + removed <= length` without overflow.
- `bloodworks.fits(current, added, cap)` — checks `current + added <= cap` without overflow.

## Data model

```text
Edit     { offset: u64, remove: u64, insert: str }
Request  { text: str, edits: Vec<Edit> }
Response { ok: bool, error: str, text: str,
           edits_applied: u64, bytes_removed_total: u64,
           bytes_inserted_total: u64, result_len: u64, size_delta: i64 }
```

`size_delta = result_len - text.len()` as a signed byte delta. It is negative for deletions, positive for insertions, and zero when sizes match.

## Edit admission kernel

`edit_admission(offset, removed, inserted, length)` returns true iff:

1. `inserted <= 1048576` (per-edit insert cap),
2. `valid_span(offset, removed, length)` (span fits and does not overflow),
3. `fits(length - removed, inserted, u64::MAX)` (arithmetic remains in range).

This function is the entire size-overflow guard and is exercised directly by `engine_tests.blood` and the `offset removed inserted length` CLI probe.

## Planning algorithm

`plan(req)` walks edits in ascending order while tracking a `cursor` (end of the last consumed span):

1. Reject if `edits.len() > 4096` or `text.len() > 1048576` with `input limit`.
2. For each edit:
   - Reject with `invalid edit range` if `offset < cursor`, `insert.len() > 1048576`, or `edit_admission` fails. `offset < cursor` rejects both overlapping and out-of-order edits.
   - Compute `end = offset + remove` (safe: admitted by `valid_span`).
   - Reject with `invalid UTF-8 boundary` if `offset` or `end` is not a character boundary in the source text.
   - Copy `text[cursor..offset]` into the output, checking `fits(output.len(), gap, 1 MiB)` first (`output limit`).
   - Append `insert`, checking `fits(output.len(), insert.len(), 1 MiB)` (`output limit`).
   - Advance `cursor = end`, increment counters.
3. Copy the trailing `text[cursor..]` with a final `fits` check (`output limit`).
4. Return `ok: true` with `text`, counters, `result_len`, and `size_delta`.

Failure returns a fixed shape: `ok: false`, the error message, empty `text`, and zeroed counters. This keeps CLI equality checks exact.

## Determinism and ordering

- Edits are applied in input order; they must be non-overlapping and sorted by offset.
- No map iteration, time, randomness, or environment lookups influence `plan`.
- `process_json` decodes with `std.json.decode<Request>` and encodes the response; decode failure raises `std.json.Bad`, which the CLI maps to exit code `2`.

## Desktop mirroring

`desktop/kernel.blood` and `desktop/engine.blood` are byte-for-byte copies of the CLI domain prefixes with `namespace blood_code` rewritten to `namespace code_desktop` and benchmark functions removed. `.github/workflows/desktop.yml` asserts this equality so the UI cannot drift from the CLI. `desktop/main.blood` only adds state, view, and message handling (`Analyze`, `Edit`, `LoadSample`, `Clear`).

## CLI exit codes

| Code | Meaning |
| --- | --- |
| 0 | Domain response written (including `ok: false` domain rejections) |
| 1 | I/O failure |
| 2 | Malformed JSON, malformed input, overflow, or bad argument shape |

## Evaluation harness

`evals/eval.blood` defines `EvalCase`, `EvalReport`, `score_bps` (nearest basis point), `threshold_ok`, `responses_equal` (compares every response field), and `eval_main`. A nested `blood_code.eval_app` namespace provides `main` for binary building. `evals/run.py` builds it, passes the case file path, parses the JSON report, and fails unless `pass_rate_bps >= 9000`.
