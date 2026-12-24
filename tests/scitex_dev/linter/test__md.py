"""Which fenced blocks of a Markdown file the linter reads as Python."""

from __future__ import annotations

import pytest

from scitex_dev.linter._md import _iter_python_blocks, lint_md


@pytest.mark.parametrize(
    "text,expected",
    [
        pytest.param("```python\nx = 1\n```\n", [(0, 2, "x = 1\n")], id="plain"),
        pytest.param(
            "```py title=a\nx = 1\n```\ntext\n```Python\ny = 2\n```\n",
            [(0, 2, "x = 1\n"), (1, 6, "y = 2\n")],
            id="two-blocks",
        ),
        pytest.param("~~~python\nx = 1\n~~~\n", [(0, 2, "x = 1\n")], id="tildes"),
        pytest.param("a\n```python\nx = 1\n", [(0, 3, "x = 1\n")], id="unclosed"),
        pytest.param(
            "````markdown\n```python\nx = 1\n```\n````\n", [], id="inside-longer-fence"
        ),
        pytest.param(
            "~~~text\n```python\nx = 1\n```\n~~~\n", [], id="inside-tilde-fence"
        ),
        pytest.param(
            "````python\ns = '''\n```\n'''\n````\n",
            [(0, 2, "s = '''\n```\n'''\n")],
            id="shorter-fence-in-python",
        ),
        pytest.param("```bash\nls\n```\n", [], id="other-language"),
        pytest.param("```python3\nx = 1\n```\n", [], id="longer-word"),
        pytest.param(
            "```python\ns = '\x0c'\n```\n```py\ny = 2\n```\n",
            [(0, 2, "s = '\x0c'\n"), (1, 5, "y = 2\n")],
            id="form-feed-is-no-new-line",
        ),
    ],
)
def test_python_blocks_follow_the_markdown_fences(text, expected):
    # Arrange
    source = text
    # Act
    blocks = list(_iter_python_blocks(source))
    # Assert
    assert blocks == expected


@pytest.mark.parametrize("fence", ["```", "~~~"])
def test_an_issue_carries_the_line_of_the_document(tmp_path, fence):
    # Arrange
    path = tmp_path / "README.md"
    path.write_text(
        f'# Title\n\n{fence}python\nimport numpy as np\nnp.save("a.npy", x)\n{fence}\n'
    )
    # Act
    issues = lint_md(path)
    # Assert
    assert {issue.line for issue in issues} == {5}


# EOF
