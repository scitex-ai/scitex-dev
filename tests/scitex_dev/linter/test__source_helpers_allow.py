"""Which rules a ``# stx-allow`` comment switches off."""

import pytest

from scitex_dev.linter._source_helpers import _is_allowed_by_comment


@pytest.mark.parametrize(
    "comment,allowed",
    [
        ("# stx-allow", True),
        ("# stx-allow (reason: x)", True),
        ("# stx-allow: STX-S003", True),
        ("# stx-allow: STX-I001, STX-S003 (reason: x)", True),
        ("# stx-allow: STX-S004", False),
        ("# stx-allow: fallback (reason: x)", False),
        ("# stx-allow:", False),
        ("# nothing", False),
    ],
)
def test_only_a_named_rule_or_no_name_at_all_allows(comment, allowed):
    # Arrange
    line = f"x = 1  {comment}"
    # Act
    result = _is_allowed_by_comment(line, "STX-S003")
    # Assert
    assert result is allowed
