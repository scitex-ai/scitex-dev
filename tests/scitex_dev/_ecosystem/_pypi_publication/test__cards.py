"""Cards: one per (repo, tag), updated not duplicated, resolved once shipped."""

from dataclasses import replace
from datetime import timedelta

from scitex_dev._ecosystem._pypi_publication import (
    build_card_id,
    load_config,
    write_cards,
)
from scitex_dev._ecosystem._pypi_publication._model import (
    OK,
    RepoResult,
    classify_release,
)

from ._fixtures import NOW, MemoryCardStore

CFG = load_config().card
CARD_ID = "pypi-unpublished-scitex-plt-v0-24-9"


def _alert(repo="scitex-plt", tag="v0.24.9"):
    return classify_release(
        repo=repo,
        dist=repo,
        tag=tag,
        tag_date=NOW - timedelta(days=110),
        pypi_versions=["0.24.6"],
        now=NOW,
        threshold_hours=24,
    )


def _shipped():
    return RepoResult(
        repo="scitex-plt",
        klass=OK,
        dist="scitex-plt",
        tag="v0.24.10",
        pypi_latest="0.24.10",
    )


def test_card_id_is_stable_and_valid():
    # Arrange
    parts = ("pypi-unpublished", "scitex-plt", "v0.24.9")
    # Act
    card_id = build_card_id(*parts)
    # Assert
    assert card_id == CARD_ID


def test_first_run_creates_a_card_to_work_on_not_a_question():
    # Arrange
    store = MemoryCardStore()
    # Act
    write_cards([_alert()], CFG, store, NOW)
    # Assert
    card = store.cards[CARD_ID]
    assert (card["status"], card["blocker"], card["scope"], card["repo"]) == (
        "in_progress",
        "none",
        "org-ci",
        "scitex-plt",
    )


def test_card_title_names_the_failing_release():
    # Arrange
    store = MemoryCardStore()
    # Act
    write_cards([_alert()], CFG, store, NOW)
    # Assert
    assert "scitex-plt v0.24.9" in store.cards[CARD_ID]["title"]


def test_second_run_updates_the_same_card():
    # Arrange
    store = MemoryCardStore()
    write_cards([_alert()], CFG, store, NOW)
    # Act
    actions = write_cards([_alert()], CFG, store, NOW + timedelta(days=1))
    # Assert
    assert [a["action"] for a in actions] == ["updated"]


def test_second_run_does_not_duplicate_the_card():
    # Arrange
    store = MemoryCardStore()
    write_cards([_alert()], CFG, store, NOW)
    # Act
    write_cards([_alert()], CFG, store, NOW + timedelta(days=1))
    # Assert
    assert list(store.cards) == [CARD_ID]


def test_a_card_a_human_closed_is_left_alone():
    # Arrange
    store = MemoryCardStore([{"id": CARD_ID, "status": "done", "repo": "scitex-plt"}])
    # Act
    actions = write_cards([_alert()], CFG, store, NOW)
    # Assert
    assert (actions[0]["action"], store.cards[CARD_ID]["status"]) == (
        "closed-left-alone",
        "done",
    )


def test_open_card_is_resolved_when_the_repo_is_ok_again():
    # Arrange
    store = MemoryCardStore()
    write_cards([_alert()], CFG, store, NOW)
    # Act
    actions = write_cards([_shipped()], CFG, store, NOW)
    # Assert
    assert ([a["action"] for a in actions], store.cards[CARD_ID]["status"]) == (
        ["resolved"],
        "done",
    )


def test_resolution_comment_names_the_shipped_tag():
    # Arrange
    store = MemoryCardStore()
    write_cards([_alert()], CFG, store, NOW)
    # Act
    write_cards([_shipped()], CFG, store, NOW)
    # Assert
    assert "v0.24.10" in store.comments[0][1]


def test_a_repo_that_errored_never_resolves_its_card():
    # Arrange
    store = MemoryCardStore()
    write_cards([_alert()], CFG, store, NOW)
    errored = RepoResult(repo="scitex-plt", klass="error", detail="HTTP 502")
    # Act
    write_cards([errored], CFG, store, NOW)
    # Assert
    assert store.cards[CARD_ID]["status"] == "in_progress"


def test_dry_run_writes_nothing():
    # Arrange
    store = MemoryCardStore()
    # Act
    write_cards([_alert()], CFG, store, NOW, dry_run=True)
    # Assert
    assert store.cards == {}


def test_dry_run_still_reports_what_it_would_do():
    # Arrange
    store = MemoryCardStore()
    # Act
    actions = write_cards([_alert()], CFG, store, NOW, dry_run=True)
    # Assert
    assert (actions[0]["action"], actions[0]["dry_run"]) == ("created", True)


def test_the_card_goes_to_the_agent_that_owns_the_repository():
    # Arrange
    store, cfg = MemoryCardStore(), replace(CFG, owners={"scitex-plt": "cc-plt"})
    # Act
    write_cards([_alert()], cfg, store, NOW)
    # Assert
    assert (store.cards[CARD_ID]["assignee"], store.cards[CARD_ID]["agent"]) == ("cc-plt", "cc-plt")


def test_a_repository_without_an_owner_goes_to_the_fallback():
    # Arrange
    cfg = replace(CFG, owners={"scitex-io": "cc-io"})
    # Act
    owner = cfg.owner_of("scitex-plt")
    # Assert
    assert owner == CFG.assignee
