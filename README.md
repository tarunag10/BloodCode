# BloodCode

Status: **complete v1.0.0**. Native Blood JSON CLI and desktop app that validate byte edits and prevent resulting size overflow. UTF-8/rope boundaries remain external.

BloodCode is an original native coding-environment kernel. It consumes BloodWorks 0.1.1 at immutable revision `1530f09bf38057655e7bdf5b6d4a698cc35c6191` ([BloodWorks](https://github.com/tarunag10/BloodWorks)) and applies an ordered list of `{offset, remove, insert}` byte edits to a supplied text buffer.

## Capabilities

- Apply edits in order; each edit is a half-open byte span `[offset, offset + remove)` replaced by `insert`.
- Reject overlapping edits, out-of-range spans, edits that split UTF-8 code points, and overflow in offset/remove/length arithmetic.
- Enforce input and output limits: input text <= 1 MiB, at most 4096 edits, each insert <= 1 MiB, resulting text <= 1 MiB.
- Return deterministic counters: `edits_applied`, `bytes_removed_total`, `bytes_inserted_total`, `result_len`, and signed `size_delta`.
- Preserve exact error strings: `input limit`, `invalid edit range`, `invalid UTF-8 boundary`, `output limit`.
- Native desktop app (`desktop/`) to edit a request, load a sample, analyze, clear, and preview the result.

## JSON contract

Request:

```json
{"text":"hello world","edits":[{"offset":0,"remove":5,"insert":"goodbye"},{"offset":11,"remove":0,"insert":"!"}]}
```

Response:

```json
{"ok":true,"error":"","text":"goodbye world!","edits_applied":2,"bytes_removed_total":5,"bytes_inserted_total":8,"result_len":14,"size_delta":3}
```

On any domain rejection `ok` is `false`, `error` holds the message, `text` is `""`, and every counter is `0`.

## Limits

| Limit | Value |
| --- | --- |
| Input text | 1 MiB (1048576 bytes) |
| Edits per request | 4096 |
| Insert length per edit | 1 MiB |
| Resulting text | 1 MiB |
| `offset`, `remove` arithmetic | checked, no `u64` wrap |

## Commands

Requires Blood `0.0.28`, Clang 18+ and Git. Use `BLOOD_TOOLCHAIN=local` when your toolchain is installed under `~/.blood` and `~/.local/clang18`.

```sh
blood pkg lock
blood pkg fetch
blood check
blood lint
blood test
blood test --engine native
blood build blood_code.main -o app
python3 tests/integration.py
python3 evals/run.py
blood bench
```

CLI usage:

- `./app` with JSON on stdin prints the JSON response, exit `0` on success, `2` on malformed JSON/overflow.
- `./app edit-file PATH` with `{"edits":[...]}` on stdin applies edits to the file at `PATH` (read-only) and prints the response.
- Four integers `offset removed inserted length` on stdin print `accept` or `reject` via the edit-admission kernel.

Desktop:

```sh
cd desktop
blood pkg lock
blood check
blood test
blood build code_desktop.main -o desktop-app
```

## Integration and evals

- `tests/integration.py` runs `./app` on every case in `tests/cases.json`, asserts exact JSON equality and asserts malformed JSON exits `2`.
- `tests/host_integration.py` exercises the `edit-file` flow against a temporary file.
- `evals/run.py` builds `evals/eval_app` and scores `evals/cases.json`; it exits `0` only when `pass_rate_bps >= 9000`.
- `examples/valid.json` and `examples/invalid.json` are sample requests.

## Architecture

- `workflow.blood`: `Edit`, `Request`, `Response`, `plan`, `process_json`, benchmarks.
- `engine.blood`: `edit_admission` (span + size-overflow kernel) and its benchmark.
- `file_edit.blood`: read-only file edit entry point for `edit-file`.
- `main.blood`: stdin JSON CLI, file-edit CLI, admission probe.
- `desktop/`: native UI; `kernel.blood` and `engine.blood` mirror the CLI domain (verified by CI), `main.blood` holds app state and views.
- `evals/`: held-out scoring harness.
- `docs/ARCHITECTURE.md`: detailed design and invariants.

## Honest limitations

- Byte offsets are UTF-8 byte offsets, not character indices; callers must pass valid boundaries themselves (the kernel rejects invalid boundaries rather than normalizing them).
- There is no rope, undo history, syntax highlighting, or file watching; edits are applied to one supplied snapshot in one pass.
- Edits must be sorted and non-overlapping; overlapping or backwards edits are rejected instead of merged.
- The desktop preview is capped at 120 bytes plus an ellipsis and is read-only.
- The 1 MiB result cap means the kernel cannot grow a buffer beyond 1 MiB, even when the input is smaller.
