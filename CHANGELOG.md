# Changelog

## v1.0.0 (2026-12-31)

- Toolchain pinned to Blood `0.0.28` (root + desktop packages, CI workflows and SHA-256).
- Domain completion: `Response` now reports `edits_applied`, `bytes_removed_total`, `bytes_inserted_total`, `result_len` and signed `size_delta`; failures report zeroed counters.
- Validation: input text <= 1 MiB, edits <= 4096, insert length <= 1 MiB, no offset/remove overflow, non-overlapping in-order spans, UTF-8 boundary checks, and a 1 MiB result cap. Existing error strings are preserved.
- Tests: expanded `workflow_tests.blood` to 17 tests, `tests/cases.json` to 12 exact-JSON cases, `desktop/desktop_tests.blood` to 9 tests.
- Desktop app: header, description, editable request, Analyze / Load sample / Clear buttons, summary panel (edits, result length, removed/inserted bytes, size delta, status, result preview).
- Evals: new `evals/` harness with 15 held-out cases, scorer helpers, and `evals/run.py` gating at 9000 bps.
- Benchmarks: kept `bench_workflow`, added `bench_plan` and desktop `bench_desktop_action`.
- Docs: rewritten README, added CHANGELOG, LICENSE (MIT), CONTRIBUTING, `docs/ARCHITECTURE.md`, examples, evals README.
