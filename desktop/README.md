# BloodCode Desktop

Native Blood UI over the BloodCode edit kernel. `kernel.blood` and `engine.blood` mirror the CLI domain (`workflow.blood` and `engine.blood`) and are verified against them in CI; `main.blood` adds only state, layout and messages.

## Features

- Editable JSON request field preloaded with a sample.
- Buttons: **Analyze**, **Load sample**, **Clear**.
- Summary panel: edits applied, result length, bytes removed, bytes inserted, signed size delta, status line, and a 120-byte result preview.
- Errors surface the same messages as the CLI (`Invalid JSON`, `Input exceeds 1 MiB`, `invalid edit range`, `input limit`, `output limit`).

## Build and verify

```sh
cd desktop
blood pkg lock
blood check
blood test
blood test --engine native
blood build code_desktop.main -o desktop-app
blood bench
```

`desktop_tests.blood` covers initial state, edit input handling, Analyze happy path, malformed input, invalid range, oversized input, scene button activation, Clear, and Load sample.
