"""An enforced check that gives no answer blocks; an advisory one does not."""

import pytest

from scitex_dev.gate import GateCheck, GateConfig, GateResult, run_gate
from scitex_dev._cli.gate._cmd import _render_human

STAGE = "pre-submission"


def _offer(check_id, stage=STAGE, requires=""):
    check = GateCheck(
        check_id, stage, lambda _w, _c: GateResult(passed=True), requires=requires
    )
    return lambda: [check]


def _broken_provider():
    raise ImportError("a package that does not load")


def _run(workdir, *providers, **options):
    return run_gate(
        workdir,
        STAGE,
        extra_providers=list(providers),
        include_entry_points=False,
        include_builtins=False,
        **options,
    )


def _enforcing(*names, **more):
    return GateConfig(enforce=frozenset(names), **more)


@pytest.mark.parametrize("enforce,passed", [((), True), (("ghost",), False)])
def test_a_missing_requirement_blocks_only_when_enforced(tmp_path, enforce, passed):
    # Arrange
    provider = _offer("ghost", requires="no_such_module_xyz")
    # Act
    report = _run(tmp_path, provider, config=_enforcing(*enforce))
    # Assert
    assert report.passed is passed


def test_an_enforced_name_nobody_offers_blocks(tmp_path):
    # Arrange
    config = _enforcing("no-such-check")
    # Act
    report = _run(tmp_path, _offer("other"), config=config)
    # Assert
    assert report.blocking is True


def test_an_enforced_check_of_a_broken_provider_blocks(tmp_path):
    # Arrange
    config = _enforcing("from-the-broken-one")
    # Act
    report = _run(tmp_path, _broken_provider, config=config)
    # Assert
    assert report.blocking is True


def test_an_enforced_check_of_another_stage_does_not_block(tmp_path):
    # Arrange
    provider = _offer("later", stage="post-submission")
    # Act
    report = _run(tmp_path, provider, config=_enforcing("later"))
    # Assert
    assert report.passed is True


def test_disabling_wins_over_enforcing(tmp_path):
    # Arrange
    config = _enforcing("gone", disable=frozenset({"gone"}))
    # Act
    report = _run(tmp_path, config=config)
    # Assert
    assert report.passed is True


@pytest.mark.parametrize(
    "text,passed",
    [
        ("gate:\n\tenforce: [x]\n", False),
        ("gate: [x]\n", False),
        ("- x\n", False),
        ("project-type: research\n", True),
        ("", True),
    ],
)
def test_a_config_file_that_cannot_be_used_blocks(tmp_path, text, passed):
    # Arrange
    path = tmp_path / ".scitex" / "dev" / "config.yaml"
    path.parent.mkdir(parents=True)
    path.write_text(text)
    # Act
    report = _run(tmp_path)
    # Assert
    assert report.passed is passed


def test_the_report_shows_the_block_and_the_reason(tmp_path, capsys):
    # Arrange
    report = _run(tmp_path, config=_enforcing("no-such-check"))
    # Act
    _render_human(report)
    # Assert
    assert "no installed package offers" in "".join(capsys.readouterr())
