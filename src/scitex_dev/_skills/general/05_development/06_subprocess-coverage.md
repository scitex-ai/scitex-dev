---
description: |
  [TOPIC] Coverage of child Python processes (`patch = ["subprocess"]`)
  [DETAILS] When tests start child Python interpreters (subprocess.run([sys.executable, "-m", ...]), jupyter nbconvert --execute), their coverage is lost by default. One setting in pyproject.toml measures them: `[tool.coverage.run] patch = ["subprocess"]` with coverage>=7.10. The earlier conftest helper that wrote a .pth file into site-packages measured nothing and is to be removed.
tags: [scitex-general-package-subprocess-coverage]
---

# Subprocess coverage wiring

## When this matters

If your test suite ever spawns a child Python interpreter — e.g.:

- `subprocess.run([sys.executable, "-m", "pkg.module"], ...)` (demo smoke tests)
- `jupyter nbconvert --execute notebook.ipynb` (PS-505 example tests)
- `pytest-xdist` parallel workers (multiple worker processes)

…that child's coverage data is **dropped** in a default pytest-cov setup,
because `pytest-cov` sets `COVERAGE_FILE` to a per-test tmp dir before
`conftest.py` runs, and child processes don't know where to write.

Symptom: coverage stays mysteriously low despite covering "everything" in
tests; ~1500 LOC of `_demo_*.py` modules report 0% even when smoke tests
execute them end-to-end.

## The fix: one setting

```toml
[tool.coverage.run]
parallel = true
source = ["<import_name>"]
concurrency = ["multiprocessing", "thread"]
patch = ["subprocess"]
```

and `coverage>=7.10` in the `[dev]` extras.

- `patch = ["subprocess"]` makes coverage start itself in every child
  interpreter. The environment variables and the start file are its business.
- `parallel = true` makes every process write its own data file.
- `pytest-cov` combines the files at the end of the session.

Nothing goes into `tests/conftest.py`: no `COVERAGE_PROCESS_START`, no
`COVERAGE_FILE`, no file in site-packages.

## Remove the old helper file

Until December 2026 this page recommended a `conftest.py` function that writes
`_<import_name>_subprocess_coverage.pth` into site-packages. Remove it:

- **It measures nothing.** Python runs only those lines of a `.pth` file that
  start with `import`. The `if` and the call below it were never run. Measured:
  0 % of a child process with the file, 0 % without it.
- Packages seemed to be measured with it because coverage 7.13 and newer bring
  a start file of their own, which reads `COVERAGE_PROCESS_START`.
- **It does harm.** It stays in the environment after the tests. Where coverage
  is not installed, every start of Python prints an error.

Delete the file from existing environments, too.

## Verifying it works

Run the suite locally:

```bash
pytest -x
ls .coverage.*  # should show several .coverage.<host>.<pid> shards
coverage combine
coverage report  # should now include subprocess-only LOC
```

Without the setting, `.coverage.*` shards are absent (children don't write)
and demo modules show 0% even though `test_demos.py` executed them.

## CI side: nothing extra

pytest-cov calls `coverage combine` automatically at session end, then
emits `coverage.xml`. The Codecov upload step doesn't need to change —
the same artifact now contains subprocess coverage.

## Gotchas

- **`coverage>=7.10` required.** Older versions do not know `patch`.
- **Do not set `COVERAGE_FILE` yourself.** It belongs to the caller.

## Related skills

- `02_package/11_ci-and-codecov.md` — overall CI / codecov.yml setup.
- `05_development/07_demo-smoke-tests.md` — the demo smoke test pattern
  that this wiring exists to instrument.
- `01_ecosystem/02_dependency-and-version-pinning.md` — `[dev]` extras
  completeness rule (the reason `nbconvert` / `ipykernel` go in `[dev]`).
