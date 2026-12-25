"""What the reader gets from an installed package."""

from __future__ import annotations

import json

import pytest
from scitex_dev._skills_drift._install import collect


@pytest.fixture(scope="module")
def collected(tiny_python, tmp_path_factory):
    folder = tmp_path_factory.mktemp("collected")
    collect(tiny_python, "tinypkg", "tinypkg", folder / "input", folder / "home")
    return folder / "input"


@pytest.mark.parametrize(
    "file",
    [
        "skills/tinypkg/SKILL.md",
        "skills/tinypkg-more/SKILL.md",
        "src/_cli.py",
        "src/sub/_skills/code.py",
        "cli/tinypkg.txt",
        "cli/tinypkg-grow.txt",
    ],
)
def test_pages_source_and_commands_are_collected(collected, file):
    # Arrange
    path = collected / file
    # Act
    there = path.is_file()
    # Assert
    assert there


def test_the_pages_are_not_repeated_in_the_source(collected):
    # Arrange
    source = collected / "src"
    # Act
    pages = list(source.rglob("*.md"))
    # Assert
    assert pages == []


def test_the_version_is_the_installed_one(collected):
    # Arrange
    file = collected / "collected.json"
    # Act
    version = json.loads(file.read_text())["version"]
    # Assert
    assert version == "1.2.0"


def test_a_server_is_named_and_not_started(collected):
    # Arrange
    file = collected / "collected.json"
    # Act
    problems = json.loads(file.read_text())["problems"]
    # Assert
    assert problems == [
        "not started, its name says that it is a service: tinypkg-server"
    ]
