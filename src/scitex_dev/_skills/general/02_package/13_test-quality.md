---
description: |
  [TOPIC] Test-quality rules — the TQ family that guards against post-no-mock theater
  [DETAILS] Adopted 2026-05-14, sibling to the no-mocks rule. The no-mock rules (NM001-003) close the door on false confidence from mocks; the TQ rules close the residual theater patterns that survive: empty-assertion stubs (TQ001), AAA-marker enforcement (TQ002), descriptive-name requirement (TQ003), session-scope-with-mutation fixtures (TQ004), fixture-without-yield resource leaks (TQ005), parametrize-body conditionals (TQ006), and multi-assert-per-test (TQ007). Every test must satisfy: descriptive name (≥3 word-tokens after `test_`) + AAA marker comments (`# Arrange` / `# Act` / `# Assert` in order) + exactly one assertion. Together with no-mocks this guarantees: a failing CI line names exactly what behaviour broke. Enforced via linter rules `STX-TQ001-007` at error/warning severity, hooked into PostToolUse via `~/.claude/hooks/post-tool-use/run_lint.sh`. Read this BEFORE writing or reviewing any test in any scitex-* package.
tags: [scitex-general-package-test-quality]
---

# Test quality — TQ family

## Why

The no-mock rules (NM001-003) remove the largest source of false
confidence — but they don't catch every form of green-bar theater.
An AI asked to "make the tests pass" without mocks will still
generate `assert callable(fn)` placeholders, multi-Act tests where
the first failure masks the rest, and ambiguous names like
`def test_error()` that say nothing in CI output.

TQ closes those doors. The canonical contract:

- **TQ001** ensures every test has a real assertion.
- **TQ002** ensures every test's structure is visible (AAA markers).
- **TQ003** ensures the name says what's being tested.
- **TQ004/TQ005** ensure fixtures don't leak state or resources.
- **TQ006** ensures parametrize is one-intent-per-row.
- **TQ007** ensures one failing line in CI names exactly one
  behaviour.

## The rules

| Rule | Severity | What it catches |
| :-- | :-- | :-- |
| `STX-TQ001` | error | `test_*` function with no assertion (no `assert`, no `pytest.raises`, no `pytest.warns`, no `pytest.fail`) |
| `STX-TQ002` | error | Missing or out-of-order `# Arrange` / `# Act` / `# Assert` marker comments in the test body |
| `STX-TQ003` | error | Test name with <3 word-tokens after `test_` (e.g. `def test_foo()`, `def test_error()`) |
| `STX-TQ004` | warning | `@pytest.fixture(scope="session"/"module"/"package")` with state-mutation in body (`insert`/`write`/`append`/`update`/`set`/writable `open`) |
| `STX-TQ005` | warning | Fixture acquires a resource (`open`/`connect`/`urlopen`/`Session(`/`socket(`) but uses `return` instead of `yield` |
| `STX-TQ006` | warning | Top-level `if`/`else` inside a `@pytest.mark.parametrize`-decorated test (hides multi-intent) |
| `STX-TQ007` | error | More than one assertion in a single test function (`assert` statements + `with pytest.raises(...)` blocks combined) |
| `STX-TQ008` | warning | `RLIMIT_FSIZE` set without `sys.dont_write_bytecode = True` before it |

## Playing a full disk

Turn `.pyc` writing off **before** the limit, in the same program:

```python
sys.dont_write_bytecode = True
resource.setrlimit(resource.RLIMIT_FSIZE, (20_000, 20_000))
```

Otherwise Python 3.11 leaves cut `.pyc` files in the shared environment, and
later programs stop with `marshal data too short` (3.12 and 3.13 leave none).
A child started anew with the limit in `preexec_fn` needs
`PYTHONDONTWRITEBYTECODE=1` or `python -B`. The linter also reads programs held
in strings; it does not see `ulimit -f` or a program put together from parts.

## TQ002 marker format — three separate comment lines

The TQ002 parser is strict by design: it requires **three separate
single-line comments** spelled exactly `# Arrange`, `# Act`,
`# Assert`, in that order, each on its own line. Combined forms are
silently rejected because the rule's purpose is structural visibility:

```python
# BAD — silently rejected (TQ002 fires):
# Arrange / Act / Assert
result = fn(x)
assert result == 42

# BAD — silently rejected:
# Act / Assert
with pytest.raises(ValueError):
    fn(bad_input)

# GOOD:
# Arrange
x = 1
# Act
result = fn(x)
# Assert
assert result == 42
```

### `pytest.raises` and the `# Act` / `# Assert` split

`pytest.raises` is the one shape where Act and Assert appear to merge.
Resolve it by binding the context manager under `# Act` and entering
it under `# Assert`:

```python
def test_validate_raises_typeerror_for_non_string_input():
    # Arrange
    bad_input = 42
    # Act
    ctx = pytest.raises(TypeError)
    # Assert
    with ctx:
        validate(bad_input)
```

The same shape applies to `pytest.warns`.

## The canonical shape

```python
def test_register_creates_user_with_correct_name():
    # Arrange
    user_data = {"name": "Alice"}
    service = UserService(db=db)
    # Act
    user = service.register(user_data)
    # Assert
    assert user.name == "Alice"


def test_register_marks_new_user_active():
    # Arrange
    user_data = {"name": "Alice"}
    service = UserService(db=db)
    # Act
    user = service.register(user_data)
    # Assert
    assert user.is_active is True
```

Two separate tests for the two assertions. Shared setup goes into a
fixture; the AAA markers stay in each test body.

## Replacement patterns

> Moved to its own leaf: [13b_test-quality-replacement-patterns.md](13b_test-quality-replacement-patterns.md) — the before/after rewrites for multi-assert → split (TQ007), multi-Act → split, parametrize-body conditional → split (TQ006), and session-scope-with-mutation → immutable template + per-test copy (TQ004).

## When the replacement feels expensive

The reflex when a test starts hitting 2+ assertions is to think "this
is a workflow test; splitting it is duplicative". That reflex is the
signal that **a fixture is missing**. The two tests will share
arrange-phase setup; lift it into a fixture and each test stays a
single Act.

If a test genuinely needs to verify a multi-step workflow end-to-end,
it belongs in an integration suite under `tests/integration/`, not as
a unit test.

## Enforcement

- **Linter** (`scitex dev linter validate-files PATH`) — detects the
  rules above, including fixtures in `conftest.py`. Automatic invocation
  depends on the agent's installed hook configuration; the CLI does not
  establish that a particular editor or agent runs it on every save.
- **Audit** (`scitex dev ecosystem audit-python-apis PACKAGE --path CHECKOUT`)
  — PA-306 checks mock usage; PA-307 re-emits STX-TQ findings from `tests/`
  and repository conftests as audit errors, including linter warnings;
  `STX-TQ008` is the exception and appears as the notice PA-308, which fails nothing.
  Shared discovery honors hidden-path and Git ignore rules, retains
  untracked nonignored source, and warns when it must use its stdlib
  fallback. No discovered tests produces a visible not-run warning.

Standalone bootstrap commands use `scitex-dev` in place of `scitex dev`.
The auditor implementation is `_cli/audit/_api/_checks/_test_quality.py`;
real Git/source controls live in
`tests/scitex_dev/_cli/audit/_api/_checks/test__test_quality_discovery.py`.
Check the installed version before assuming it has the current source's
discovery behavior; passing source tests does not establish host adoption.

## Related skills

- [02_package/12_no-mocks.md](12_no-mocks.md) — Parent
  rule. TQ is downstream of NM.
- [02_package/06_project-structure-tests.md](06_project-structure-tests.md) — Where tests live.
- [02_package/11_ci-and-codecov.md](11_ci-and-codecov.md)
  — Coverage wiring; TQ-compliant tests are what makes the coverage
  number meaningful.
