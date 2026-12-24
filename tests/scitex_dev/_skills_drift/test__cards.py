"""One card per package, on a board kept in memory. The real board is never touched."""

from __future__ import annotations

import pytest
from scitex_dev._skills_drift._cards import maintainer_of, write_card

FINDINGS = [{"kind": "wrong", "page": "a.md", "why": "w", "correct": "c"}]


class Board:
    """A card board that keeps its cards in a dictionary."""

    def __init__(self):
        self.cards = {}

    def get(self, card_id):
        return self.cards.get(card_id)

    def add(self, **fields):
        self.cards[fields["id"]] = fields

    def update(self, card_id, **fields):
        self.cards[card_id].update(fields)

    def list_by_prefix(self, prefix):
        return [c for i, c in self.cards.items() if i.startswith(prefix)]


@pytest.fixture
def board(tmp_path):
    board = Board()
    write_card(board, "tiny", "1.0", FINDINGS, tmp_path, "tiny-agent")
    return board


def test_the_card_goes_to_the_maintainer(board):
    # Arrange
    card = board.cards["skills-drift-tiny-1-0"]
    # Act
    owner = card["assignee"]
    # Assert
    assert owner == "tiny-agent"


def test_an_open_card_is_renewed_and_not_doubled(board, tmp_path):
    # Arrange
    findings = FINDINGS * 2
    # Act
    write_card(board, "tiny", "1.1", findings, tmp_path, "tiny-agent")
    # Assert
    assert [c["title"] for c in board.cards.values()] == [
        "Skill pages of tiny: 2 places differ from the code (version 1.1)"
    ]


def test_a_package_with_a_longer_name_keeps_its_own_card(board, tmp_path):
    # Arrange
    longer = "tiny-hub"
    write_card(board, longer, "3.0", FINDINGS, tmp_path, longer)
    # Act
    write_card(board, "tiny", "1.1", FINDINGS * 2, tmp_path, "tiny-agent")
    # Assert
    assert "(version 3.0)" in board.cards["skills-drift-tiny-hub-3-0"]["title"]


def test_a_closed_card_is_not_opened_again(board, tmp_path):
    # Arrange
    board.cards["skills-drift-tiny-1-0"]["status"] = "done"
    # Act
    write_card(board, "tiny", "1.0", FINDINGS, tmp_path, "tiny-agent")
    # Assert
    assert [c["status"] for c in board.cards.values()] == ["done"]


@pytest.mark.parametrize("package, agent", [("tiny", "someone"), ("other", "other")])
def test_a_file_in_the_result_folder_names_the_maintainer(tmp_path, package, agent):
    # Arrange
    (tmp_path / "maintainers.yaml").write_text("tiny: someone\n")
    # Act
    found = maintainer_of(package, tmp_path)
    # Assert
    assert found == agent
