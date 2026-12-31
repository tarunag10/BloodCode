# Contributing to BloodCode

Thanks for helping improve BloodCode.

## Setup

- Install Blood `0.0.28` (`anomalyco/blood` release `v0.0.28`) and a C compiler (`clang`).
- Run `blood pkg lock` in the repository root and in `desktop/`, then `blood pkg fetch`.
- Use `BLOOD_TOOLCHAIN=local` if your toolchain lives under `~/.blood` with Clang in `~/.local/clang18/bin`.

## Checks before proposing a change

```sh
blood check
blood lint
blood test
blood test --engine native
blood build blood_code.main -o app
python3 tests/integration.py
python3 tests/host_integration.py
python3 evals/run.py
blood bench
(cd desktop && blood check && blood test && blood build code_desktop.main -o desktop-app)
```

`blood lint` must report zero findings. Every domain change must update:

- `workflow.blood` and its mirror `desktop/kernel.blood` (CI verifies the mirror; keep the CLI `workflow.blood` prefix byte-identical to `desktop/kernel.blood` apart from the namespace).
- `workflow_tests.blood` and `tests/cases.json` (exact JSON equality).
- `evals/cases.json` when new behavior should be scored.
- `CHANGELOG.md` and `docs/ARCHITECTURE.md` when semantics or limits change.

## Conventions

- Preserve existing error strings (`input limit`, `invalid edit range`, `invalid UTF-8 boundary`, `output limit`).
- Keep offsets and lengths as UTF-8 byte counts and document any new limit in the README table.
- Do not add network access, hidden state, or non-deterministic output.
