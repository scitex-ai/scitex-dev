#!/usr/bin/env python3
"""The fixer changes only what it can prove, and reports the rest."""

from __future__ import annotations

import ast
import json
import os
import stat
from types import SimpleNamespace

import pytest
from scitex_dev.linter.cli import main_group
from scitex_dev.linter.fixer import fix_file, fix_source

NAMES = ("CONFIG", "plt", "COLORS", "rngg", "logger")
HEAD = "import scitex as stx\n"
SESSION = HEAD + "@stx.session\n"


def _signature(source: str) -> ast.FunctionDef:
    """Return the first function of the fixed source; fails when it is not Python."""
    fixed = fix_source(source)
    compile(fixed, "fixed", "exec")
    return next(n for n in ast.walk(ast.parse(fixed)) if isinstance(n, ast.FunctionDef))


# --------------------------------------------------------------------------
# Calls that stay as they are
# --------------------------------------------------------------------------

KEPT_CALLS = [
    pytest.param(
        "df = pd.read_csv('a.csv', sep=';', nrows=5)\n", id="read_csv-options"
    ),
    pytest.param("df = pd.read_csv('a.tsv')\n", id="read_csv-of-another-type"),
    pytest.param("df = pd.read_csv(StringIO(text))\n", id="read_csv-of-a-buffer"),
    pytest.param("df = pd.read_csv('https://x.org/a.csv')\n", id="read_csv-of-a-url"),
    pytest.param(
        "fig.savefig('a.png', dpi=600, transparent=True)\n", id="savefig-options"
    ),
    pytest.param("pdf.savefig(fig)\n", id="savefig-into-an-open-pdf"),
    pytest.param("x = np.load('a.npy', mmap_mode='r')\n", id="load-options"),
    pytest.param("np.save('a', x)\n", id="save-without-a-file-type"),
    pytest.param(
        "np.save(\n    'a.npy',  # raw\n    x,\n)\n", id="save-with-a-comment"
    ),
    pytest.param("stx = 1\nx = np.load('a.npy')\n", id="stx-is-another-name"),
]


@pytest.mark.parametrize("source", KEPT_CALLS)
def test_call_that_may_lose_something_stays(source):
    # Arrange
    before = source
    # Act
    after = fix_source(source)
    # Assert
    assert after == before


def test_call_with_options_is_reported_with_its_line():
    # Arrange
    notes: list = []
    source = "import pandas as pd\ndf = pd.read_csv('a.csv', sep=';')\n"
    # Act
    fix_source(source, not_fixed=notes)
    # Assert
    assert [(line, "(sep)" in reason) for line, reason in notes] == [(2, True)]


# --------------------------------------------------------------------------
# Calls that are turned
# --------------------------------------------------------------------------

TURNED_CALLS = [
    pytest.param(
        HEAD + 'plt.savefig(r"figures/plot.png")\n',
        HEAD + 'stx.io.save(plt, r"./figures/plot.png")\n',
        id="figure-in-a-relative-directory",
    ),
    pytest.param(
        HEAD + "x = pd.read_csv('../data/input.csv')\n",
        HEAD + "x = stx.io.load('../data/input.csv')\n",
        id="parent-directory-stays",
    ),
    pytest.param(
        HEAD + "x = np.load('/data/input.npy')\n",
        HEAD + "x = stx.io.load('/data/input.npy')\n",
        id="absolute-path-stays",
    ),
    pytest.param(
        HEAD + 'x = pd.read_csv(f"{folder}/input.csv")\n',
        HEAD + 'x = stx.io.load(f"{folder}/input.csv")\n',
        id="computed-path-stays",
    ),
    pytest.param(
        HEAD + "x = f('日本語', np.load('a.npy'))\n",
        HEAD + "x = f('日本語', stx.io.load('./a.npy'))\n",
        id="text-of-several-bytes-before-the-call",
    ),
    pytest.param(
        "from __future__ import annotations\n\nx = np.load('a.npy')\n",
        "from __future__ import annotations\n\n"
        + HEAD
        + "x = stx.io.load('./a.npy')\n",
        id="future-import-stays-first",
    ),
    pytest.param(
        "#!/usr/bin/env python3\n'''Doc.'''\nx = np.load('a.npy')\n",
        "#!/usr/bin/env python3\n'''Doc.'''\n" + HEAD + "x = stx.io.load('./a.npy')\n",
        id="first-line-and-docstring-stay-first",
    ),
    pytest.param(
        "import scitex_io\nx = np.load('a.npy')\n",
        HEAD + "import scitex_io\nx = stx.io.load('./a.npy')\n",
        id="another-scitex-import-is-not-stx",
    ),
    pytest.param(
        HEAD + "np.save('b.npy', np.load('a.npy'))\n",
        HEAD + "stx.io.save(stx.io.load('./a.npy'), './b.npy')\n",
        id="call-inside-a-call",
    ),
    pytest.param(
        HEAD + "x = np.load(\n    'a.npy',  # raw\n)\n",
        HEAD + "x = stx.io.load(\n    './a.npy',  # raw\n)\n",
        id="comment-inside-the-call",
    ),
]


@pytest.mark.parametrize("source,expected", TURNED_CALLS)
def test_plain_call_is_turned_and_the_rest_stays(source, expected):
    # Arrange
    wanted = expected
    # Act
    after = fix_source(source)
    # Assert
    assert after == wanted


# --------------------------------------------------------------------------
# Session functions
# --------------------------------------------------------------------------

SIGNATURES = [
    pytest.param("def main(a=1): return run(a)\n", id="body-on-the-same-line"),
    pytest.param(
        "def main(\n    a=1,  # seconds, not ms\n) -> int:\n    return a\n",
        id="comment-and-return-type",
    ),
    pytest.param(
        "def main(\n    a=1,\n):  # entry\n    return a\n", id="comment-after-colon"
    ),
    pytest.param("def main(a=1, **more):\n    return a\n", id="double-star"),
    pytest.param(
        "def main(\n    a=1,\n    **more,\n):\n    return a\n", id="double-star-lines"
    ),
    pytest.param(
        "def main(a='\\',):', b=(1, 2)):\n    return a\n", id="quote-in-a-default"
    ),
]


@pytest.mark.parametrize("function", SIGNATURES)
def test_missing_parameters_are_added(function):
    # Arrange
    source = SESSION + function
    # Act
    args = _signature(source).args
    # Assert
    assert [arg.arg for arg in args.args + args.kwonlyargs][-5:] == list(NAMES)


def test_return_type_stays():
    # Arrange
    source = SESSION + "def main(a: int = 1) -> int:\n    return a\n"
    # Act
    function = _signature(source)
    # Assert
    assert ast.unparse(function.returns or ast.Constant(None)) == "int"


def test_comment_in_the_signature_stays_with_its_parameter():
    # Arrange
    source = SESSION + "def main(\n    a=1,  # seconds, not ms\n):\n    return a\n"
    # Act
    fixed = fix_source(source)
    # Assert
    assert "    a=1,  # seconds, not ms\n    CONFIG=stx.session.INJECTED,\n" in fixed


def test_session_without_a_scitex_import_is_reported():
    # Arrange
    notes: list = []
    source = "@session\ndef main():\n    pass\n"
    # Act
    fixed = fix_source(source, not_fixed=notes)
    # Assert
    assert (fixed, [line for line, _ in notes]) == (source, [2])


# --------------------------------------------------------------------------
# Style deletions
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "source,expected",
    [
        pytest.param(
            "ax.set_title('日本語', fontsize=12)\n",
            "ax.set_title('日本語')\n",
            id="text-of-several-bytes",
        ),
        pytest.param("x = 1; plt.show()\n", "x = 1; plt.show()\n", id="shared-line"),
        pytest.param("plt.show()  # keep\n", "plt.show()  # keep\n", id="comment"),
        pytest.param(
            "f(figsize=(6, 3), lw=2)\nif a:\n    plt.show()\n",
            "f()\nif a:\n    plt.show()\n",
            id="only-statement-of-a-block",
        ),
    ],
)
def test_style_deletion_takes_nothing_else(source, expected):
    # Arrange
    wanted = expected
    # Act
    after = fix_source(source)
    # Assert
    assert after == wanted


# --------------------------------------------------------------------------
# Files
# --------------------------------------------------------------------------

DIRTY = HEAD + "np.save('a.npy', x)\n"


@pytest.fixture
def linked(tmp_path):
    """A file with a second name, and a link to it."""
    path, twin, link = tmp_path / "a.py", tmp_path / "twin.py", tmp_path / "link.py"
    path.write_text(DIRTY)
    path.chmod(0o750)
    os.link(path, twin)
    link.symlink_to(path)
    fix_file(str(link))
    return SimpleNamespace(path=path, twin=twin, link=link)


def test_file_is_replaced_as_a_whole(linked):
    # Arrange
    old = linked.twin
    # Act
    text = old.read_text()
    # Assert
    assert text == DIRTY


def test_replaced_file_keeps_its_mode_and_its_link(linked):
    # Arrange
    new = linked.path.stat()
    # Act
    found = (stat.S_IMODE(new.st_mode), linked.link.is_symlink(), new.st_nlink)
    # Assert
    assert found == (0o750, True, 1)


def test_windows_line_ends_stay(tmp_path):
    # Arrange
    path = tmp_path / "a.py"
    path.write_bytes(DIRTY.replace("\n", "\r\n").encode())
    # Act
    fix_file(str(path))
    # Assert
    assert path.read_bytes() == b"import scitex as stx\r\nstx.io.save(x, './a.npy')\r\n"


def test_notebook_keeps_its_letters(tmp_path):
    # Arrange
    path = tmp_path / "a.ipynb"
    cell = {"cell_type": "code", "source": ["# 日本語\n", "np.save('a.npy', x)"]}
    path.write_text(json.dumps({"cells": [cell]}, ensure_ascii=False), "utf-8")
    # Act
    fix_file(str(path))
    # Assert
    assert "日本語" in path.read_text("utf-8")


# --------------------------------------------------------------------------
# The command
# --------------------------------------------------------------------------


@pytest.fixture
def run(tmp_path):
    testing = pytest.importorskip("click.testing")

    def invoke(name: str, data: bytes, *flags: str):
        path = tmp_path / name
        path.write_bytes(data)
        command = ["format-files", str(path), *flags]
        return testing.CliRunner().invoke(main_group, command)

    return invoke


def test_command_says_what_it_did_not_fix(run):
    # Arrange
    data = b"df = pd.read_csv('a.csv', sep=';')\n"
    # Act
    result = run("a.py", data)
    # Assert
    assert (
        "a.py:1: pd.read_csv: it has options" in result.stdout,
        "All files clean" in result.stdout,
    ) == (True, False)


def test_json_lists_what_was_not_fixed(run):
    # Arrange
    data = b"df = pd.read_csv('a.csv', sep=';')\n"
    # Act
    result = run("a.py", data, "--json")
    # Assert
    row = json.loads(result.stdout)["files"][0]
    assert [note["line"] for note in row.get("not_fixed", [])] == [1]


@pytest.mark.parametrize("name", ["a.py", "a.ipynb"])
def test_file_that_cannot_be_read_is_named(run, name):
    # Arrange
    data = "# caf\xe9".encode("latin-1")
    # Act
    result = run(name, data)
    # Assert
    assert (result.exit_code, "cannot be read" in result.stdout) == (1, True)


# EOF
