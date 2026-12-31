# Evals

Held-out evaluation harness for BloodCode.

## Methodology

- **Golden cases**: `evals/cases.json` contains 15 held-out cases, each with an `id`, a raw JSON `input` string (fed to `process_json`) and the exact expected `Response` object. Expected values were derived independently from the documented algorithm and verified against the native binary.
- **Coverage**: single and multi edits, pure insert/delete, replacement, append, identity (no edits), adjacent edits, UTF-8 boundary violations, overlapping edits, offset/remove past EOF.
- **Scoring**: a case passes only when every field of the decoded response matches (`ok`, `error`, `text`, `edits_applied`, `bytes_removed_total`, `bytes_inserted_total`, `result_len`, `size_delta`). `score_bps = round(10000 * passed / total)` with half-up rounding; an empty case set scores `0`.
- **Threshold**: the binary exits `0` iff `pass_rate_bps >= 9000` (90%). `run.py` additionally asserts the threshold.

## Files

- `cases.json`: held-out inputs and expected responses.
- `eval.blood`: `namespace blood_code` — `EvalCase`, `EvalReport`, scorer helpers (`score_bps`, `threshold_ok`, `responses_equal`) and `pub fn eval_main() -> u8`. Also defines `namespace blood_code.eval_app` with `pub fn main` so `blood build blood_code.eval_app.main -o evals/eval_app` produces the binary.
- `eval_tests.blood`: unit tests for scorer rounding, threshold boundary, and full-field response equality.
- `run.py`: builds `evals/eval_app`, runs it on `cases.json` (or a path argument), prints the pass summary, and exits non-zero below threshold.

## Running

```sh
python3 evals/run.py
```

Expected output: `evals: 15/15 passed (10000 bps, 0 failed)`.
