# BloodCode

**Experimental v0.2 JSON CLI; not a finished desktop application.** Original native coding environment; this kernel validates byte edits and prevents resulting size overflow. UTF-8/rope boundaries remain external.

Consumes BloodWorks 0.1.1 at immutable revision `1530f09bf38057655e7bdf5b6d4a698cc35c6191`. [BloodWorks](https://github.com/tarunag10/BloodWorks).

## Run native CLI

Requires Blood 0.0.26, Clang 16+ and Git. Run `blood pkg lock`, `blood pkg fetch`, `blood check`, `blood lint`, `blood test --engine native`, `blood build blood_code.main -o app`, then `printf '2 3 5 10\n' | ./app`. The legacy command accepts four unsigned decimal fields separated by spaces. The v0.2 command accepts a JSON object on stdin, returning a structured JSON result. Malformed input exits 2. Domain rejection returns an object with ok=false. This command is a small deterministic kernel interface, not a GUI.

## Structured workflow

Applies a batch of ordered, nonoverlapping UTF-8 byte edits to a document. Offsets refer to the original text. Rejects overlapping ranges, non-boundary offsets, and output beyond one MiB.

```sh
./app < tests/example.json
```

Input and expected response examples are in `tests/cases.json`. The CLI is read-only and does not execute external applications. The maximum input size is 1 MiB. Verify the full JSON output and malformed input handling with `python3 tests/integration.py` after building.

## Contract

`edit_admission(offset: u64, removed: u64, inserted: u64, length: u64) -> bool`

## Benchmarks

Run `blood bench` on the same pinned toolchain and hardware for repeated results. No measured results have been claimed before CI verification.

## Remaining work

Text buffer, LSP, syntax highlighting, ContextForge and AI Switchboard adapters, PTY, Git, review and UI.

The compiler is pre-alpha. Use reviewed mature external components for security-sensitive networking, credentials and native sandboxing.

## Read-only real file editing (v0.3)

`./app edit-file path/to/source.txt < edits.json` reads a regular UTF-8 file up to 1 MiB and returns the proposed edited text as JSON. Use `{"edits":[{"offset":0,"remove":0,"insert":"prefix"}]}` as input. It never modifies the original. Opt-in write-back, editor UI and language servers are unimplemented.
