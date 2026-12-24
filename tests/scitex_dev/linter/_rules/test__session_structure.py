"""Tests for the in-house STX-S001-S008 structure rules.

Absorbed from the scitex-umbrella plugin (``scitex._linter_plugin``)
into the engine registry (umbrella-thinning Phase A). They must be
discoverable straight from ``scitex_dev.linter._rules.ALL_RULES``.

The ``requires`` gate is intentionally NOT uniform: S001/S003/S004/S006 are
about the ``@session`` decorator (``scitex_session`` or the umbrella), S005
is about ``import scitex`` (the umbrella), and S002/S007/S008 are generic
structure/naming checks with no gate.
"""

import pytest

from scitex_dev.linter._packages import detect

from scitex_dev.linter._rules import ALL_RULES
from scitex_dev.linter._rules import _session_structure as ss

S_RULES = [
    ss.S001,
    ss.S002,
    ss.S003,
    ss.S004,
    ss.S005,
    ss.S006,
    ss.S007,
    ss.S008,
]
S_IDS = [f"STX-S00{i}" for i in range(1, 9)]

GATES = {
    "STX-S001": "scitex_session",
    "STX-S003": "scitex_session",
    "STX-S004": "scitex_session",
    "STX-S005": "scitex",
    "STX-S006": "scitex_session",
}
UNGATED = {"STX-S002", "STX-S007", "STX-S008"}


@pytest.mark.parametrize("rule_id", S_IDS)
def test_structure_rule_is_registered_in_all_rules(rule_id):
    # Arrange
    # Act
    rule = ALL_RULES.get(rule_id)
    # Assert
    assert rule is not None, f"{rule_id} not in engine ALL_RULES"


@pytest.mark.parametrize("rule_id", sorted(GATES))
def test_gated_structure_rule_names_the_package_it_is_about(rule_id):
    # Arrange
    rule = ALL_RULES[rule_id]
    # Act
    # Assert
    assert rule.requires == GATES[rule_id]


@pytest.mark.parametrize("rule_id", sorted(UNGATED))
def test_generic_structure_rule_is_ungated(rule_id):
    """S002/S007/S008 fire regardless of scitex install — verbatim behavior."""
    # Arrange
    rule = ALL_RULES[rule_id]
    # Act
    # Assert
    assert rule.requires == ""


@pytest.mark.parametrize("rule", S_RULES)
def test_structure_rule_category_is_structure(rule):
    # Arrange
    # Act
    # Assert
    assert rule.category == "structure"


def test_module_exposes_all_eight_structure_rule_ids():
    # Arrange
    # Act
    got = sorted(r.id for r in S_RULES)
    # Assert
    assert got == sorted(S_IDS)


def test_s001_is_error_severity():
    # Arrange
    # Act
    # Assert
    assert ALL_RULES["STX-S001"].severity == "error"


# ---------------------------------------------------------------------- #
# The standalone package: `import scitex_session as sess`, no umbrella.    #
# ---------------------------------------------------------------------- #

_STANDALONE = """{imports}

@{decorator}
def main(CONFIG=1, COLORS=1, logger=1, plt=1, rngg=1):
    return 0

if __name__ == "__main__":
    main()
"""


@pytest.mark.parametrize(
    "imports,decorator",
    [
        ("import scitex_session as sess", "sess.session"),
        ("import scitex_session", "scitex_session.session"),
        ("from scitex_session import session as tracked", "tracked"),
    ],
)
def test_correct_standalone_session_script_raises_no_session_rule(
    observe_lint, imports, decorator
):
    # Arrange
    source = _STANDALONE.format(imports=imports, decorator=decorator)
    # Act
    requests, _ = observe_lint(source, filepath="analyse.py")
    # Assert
    assert {rule.id for rule in requests} & set(GATES) == set()


def test_attribute_of_another_package_is_not_a_session(observe_lint):
    # Arrange
    source = _STANDALONE.format(
        imports="import requests as sess", decorator="sess.session"
    )
    # Act
    requests, _ = observe_lint(source, filepath="analyse.py")
    # Assert
    assert "STX-S001" in {rule.id for rule in requests}


def test_faulty_standalone_session_is_checked(observe_lint):
    # Arrange
    source = "import scitex_session as sess\n\n@sess.session\ndef main():\n    pass\n"
    # Act
    requests, _ = observe_lint(source, filepath="analyse.py")
    # Assert
    assert {rule.id for rule in requests} >= {"STX-S004", "STX-S006"}


# ---------------------------------------------------------------------- #
# STX-S006 behavioural — #60 regression + kwonly/posonly detection.       #
# ---------------------------------------------------------------------- #
# The legacy scitex._linter_plugin S006 dereferenced .id on the default-
# value / annotation AST of each injected param, which NPE'd on any
# real-world @stx.session script that used annotated args or stx.session.
# INJECTED defaults (the canonical pattern). umbrella-thinning Phase A
# (commit 4beb9f4) rewrote S006 to compare arg.arg name strings only —
# never the value/annotation node — eliminating the .id-on-None path.
# These tests pin that behaviour: lint_source MUST NOT raise on the
# neurovista repro, AND S006 MUST detect INJECTED params declared as
# keyword-only (behind `*`) or positional-only (after `/`).


def _s006_snapshot(source, observe_lint):
    from scitex_dev.linter.config import LinterConfig

    requests, issues = observe_lint(source, filepath="<test>", config=LinterConfig())
    return ([rule for rule in requests if rule.id == "STX-S006"],
            [issue for issue in issues if issue.rule.id == "STX-S006"])


def test_s006_neurovista_pattern_does_not_raise_npe(observe_lint):
    """#60 — annotated args + INJECTED defaults must not NPE on .id."""
    # Arrange
    source = (
        "import scitex as stx\n"
        "\n"
        "@stx.session\n"
        "def main(\n"
        "    data_path: str,\n"
        "    threshold: float = 0.5,\n"
        "    CONFIG=stx.session.INJECTED,\n"
        "    plt=stx.session.INJECTED,\n"
        "    COLORS=stx.session.INJECTED,\n"
        "    rngg=stx.session.INJECTED,\n"
        "    logger=stx.session.INJECTED,\n"
        "):\n"
        "    return 0\n"
    )
    # Act
    requests, emitted = _s006_snapshot(source, observe_lint)
    # Assert
    assert (requests, emitted) == ([], [])


def test_s006_detects_keyword_only_injected_params(observe_lint):
    """S006 must see INJECTED params declared behind a `*` separator."""
    # Arrange
    source = (
        "import scitex as stx\n"
        "\n"
        "@stx.session\n"
        "def main(\n"
        "    *,\n"
        "    CONFIG=stx.session.INJECTED,\n"
        "    plt=stx.session.INJECTED,\n"
        "    COLORS=stx.session.INJECTED,\n"
        "    rngg=stx.session.INJECTED,\n"
        "    logger=stx.session.INJECTED,\n"
        "):\n"
        "    return 0\n"
    )
    # Act
    requests, emitted = _s006_snapshot(source, observe_lint)
    # Assert
    assert (requests, emitted) == ([], [])


def test_s006_detects_positional_only_injected_params(observe_lint):
    """S006 must see INJECTED params declared before a `/` separator."""
    # Arrange
    source = (
        "import scitex as stx\n"
        "\n"
        "@stx.session\n"
        "def main(\n"
        "    CONFIG=stx.session.INJECTED,\n"
        "    plt=stx.session.INJECTED,\n"
        "    /,\n"
        "    COLORS=stx.session.INJECTED,\n"
        "    rngg=stx.session.INJECTED,\n"
        "    logger=stx.session.INJECTED,\n"
        "):\n"
        "    return 0\n"
    )
    # Act
    requests, emitted = _s006_snapshot(source, observe_lint)
    # Assert
    assert (requests, emitted) == ([], [])


def test_s006_requests_missing_params_and_honors_availability(observe_lint):
    """Missing parameters must still produce a real S006 request."""
    # Arrange
    source = (
        "import scitex as stx\n"
        "\n"
        "@stx.session\n"
        "def main(CONFIG=stx.session.INJECTED, plt=stx.session.INJECTED):\n"
        "    return 0\n"
    )
    expected_missing = ("COLORS", "rngg", "logger")
    # Act
    requests, emitted = _s006_snapshot(source, observe_lint)
    message = requests[0].message if requests else ""
    # Assert
    assert (len(requests), all(name in message for name in expected_missing),
            len(emitted)) == (1, True, int(detect()["scitex"]))


def test_s006_bare_function_requests_all_missing_params(observe_lint):
    """`def main():` with @stx.session — no NPE, S006 lists all 5 missing."""
    # Arrange
    source = (
        "import scitex as stx\n"
        "\n"
        "@stx.session\n"
        "def main():\n"
        "    return 0\n"
    )
    expected_missing = ("CONFIG", "plt", "COLORS", "rngg", "logger")
    # Act
    requests, emitted = _s006_snapshot(source, observe_lint)
    message = requests[0].message if requests else ""
    # Assert
    assert (len(requests), all(name in message for name in expected_missing),
            len(emitted)) == (1, True, int(detect()["scitex"]))
