#!/usr/bin/env python3
# File: tests/scitex_dev/_ecosystem/_pypi_publication/test__bulk.py
"""The one-request GitHub source: what it asks, and what it answers from memory."""

from datetime import datetime, timezone

import pytest

from scitex_dev._ecosystem._pypi_publication import (
    BulkSource,
    load_config,
    run_audit,
)
from scitex_dev._ecosystem._pypi_publication._bulk import describe_run
from scitex_dev._ecosystem._pypi_publication._model import UNPUBLISHED


def node(name, tags=(), pyproject=None, **more):
    base = {
        "name": name,
        "isArchived": False,
        "isFork": False,
        "defaultBranchRef": {"name": "develop"},
        "object": {"text": pyproject} if pyproject else None,
        "refs": {"nodes": [{"name": n, "target": t} for n, t in tags]},
    }
    return {**base, **more}


class Pages:
    """A GitHub that answers with prepared pages and counts the requests."""

    def __init__(self, *pages):
        self.pages, self.asked = list(pages), []

    def __call__(self, variables):
        self.asked.append(variables)
        at = len(self.asked)
        info = {"hasNextPage": at < len(self.pages), "endCursor": f"c{at}"}
        repos = {"pageInfo": info, "nodes": self.pages[at - 1]}
        return {"data": {"organization": {"repositories": repos}}}


ANNOTATED = ("v1.1.0", {"tagger": {"date": "2026-12-24T03:04:05Z"}})
LIGHT = ("v1.0.0", {"committedDate": "2026-12-01T00:00:00Z"})


def loaded(*pages):
    source = BulkSource(Pages(*pages))
    source.list_repos("org")
    return source


def test_every_page_is_read_with_the_cursor_of_the_one_before():
    # Arrange
    github = Pages([node("a")], [node("b")])
    # Act
    BulkSource(github).list_repos("org")
    # Assert
    assert github.asked == [{"org": "org"}, {"org": "org", "after": "c1"}]


def test_repositories_of_all_pages_are_listed():
    # Arrange
    source = BulkSource(Pages([node("a")], [node("b", isArchived=True)]))
    # Act
    found = [(r.name, r.archived, r.default_branch) for r in source.list_repos("org")]
    # Assert
    assert found == [("a", False, "develop"), ("b", True, "develop")]


def test_the_answers_come_from_memory():
    # Arrange
    github = Pages([node("a", [ANNOTATED], "[project]\nname='a'")])
    source = BulkSource(github)
    source.list_repos("org")
    # Act
    source.list_tags("org", "a")
    source.read_file("org", "a", "pyproject.toml", "v1.1.0")
    source.read_tag_date("org", "a", "v1.1.0")
    # Assert
    assert len(github.asked) == 1


@pytest.mark.parametrize(
    "tag, day",
    [
        ("v1.1.0", datetime(2026, 12, 24, 3, 4, 5, tzinfo=timezone.utc)),
        ("v1.0.0", datetime(2026, 12, 1, tzinfo=timezone.utc)),
    ],
)
def test_annotated_and_light_tags_have_their_date(tag, day):
    # Arrange
    source = loaded([node("a", [ANNOTATED, LIGHT])])
    # Act
    found = source.read_tag_date("org", "a", tag)
    # Assert
    assert found == day


def test_a_repository_without_branch_tags_or_pyproject_is_empty_not_an_error():
    # Arrange
    source = loaded([node("a", defaultBranchRef=None, refs=None)])
    # Act
    found = source.list_tags("org", "a"), source.read_file("org", "a", "pyproject.toml", "main")
    # Assert
    assert found == ([], None)


class PyPI(dict):
    """dist -> versions; a name that is not there is a 404 (None)."""

    __call__ = dict.get


@pytest.fixture
def renamed():
    """Audit repository `a`: released as `old`, then renamed to `new` on HEAD."""

    def audit(pypi, asked):
        def read(org, repo, path, ref):
            asked.append((repo, path, ref))
            return "[project]\nname='old'"

        github = Pages([node("a", [ANNOTATED], "[project]\nname='new'")])
        no_runs = {"workflow_runs": []}
        source = BulkSource(github, get=lambda _: no_runs, read=read)
        now = datetime(2026, 12, 25, tzinfo=timezone.utc)
        (row,) = run_audit(load_config(), source, PyPI(pypi), now=now)
        return row

    return audit


@pytest.mark.parametrize(
    "pypi, verdict",
    [
        ({"old": ["1.0.0"]}, (UNPUBLISHED, "old")),
        ({"old": ["1.1.0"]}, ("ok", "old")),
        ({"old": ["1.1.0"], "new": ["0.1.0"]}, ("ok", "old")),
        ({}, ("no-pypi", "old")),
    ],
)
def test_a_release_is_looked_up_under_the_name_it_was_released_with(
    renamed, pypi, verdict
):
    # Arrange
    asked = []
    # Act
    row = renamed(pypi, asked)
    # Assert
    assert (row.klass, row.dist) == verdict


@pytest.mark.parametrize(
    "published, requests", [("1.1.0", 0), ("1.0.0", 1)]
)
def test_the_file_at_the_tag_is_read_only_for_a_release_not_found(
    renamed, published, requests
):
    # Arrange
    asked = []
    # Act
    renamed({"new": [published]}, asked)
    # Assert
    assert asked == [("a", "pyproject.toml", "v1.1.0")] * requests


def test_an_error_of_github_is_raised_and_not_an_empty_organisation():
    # Arrange
    source = BulkSource(lambda _: {"errors": [{"message": "rate limited"}], "data": None})
    # Act
    asked = pytest.raises(RuntimeError, match="rate limited")
    # Assert
    with asked:
        source.list_repos("org")


def run(**more):
    return {"id": 7, "name": "release", "status": "completed", "conclusion": "success", "html_url": "U", **more}


@pytest.mark.parametrize(
    "last, jobs, said",
    [
        (None, {}, "no workflow ran for this tag"),
        (run(status="queued"), {}, "the release run is still queued: U"),
        (run(conclusion="failure"), {"test": "failure", "publish": "skipped"}, "the last release run failed at test: U"),
        (run(), {"test": "success", "publish": "skipped"}, "the last release run is green but skipped publish: U"),
        (run(), {"test": "success", "publish": "success"}, "the last release run ended with success: U"),
    ],
)
def test_the_place_where_a_release_stopped_is_named(last, jobs, said):
    # Arrange
    listed = [{"name": name, "conclusion": end} for name, end in jobs.items()]
    # Act
    found = describe_run(last, listed)
    # Assert
    assert found == said


def test_the_release_run_is_chosen_among_the_runs_of_the_tag():
    # Arrange
    answers = {
        "repos/o/a/actions/runs?branch=v1.0.0&per_page=20": {"workflow_runs": [run(id=1, name="docs"), run(id=2)]},
        "repos/o/a/actions/runs/2/jobs?per_page=100": {"jobs": [{"name": "publish", "conclusion": "failure"}]},
    }
    # Act
    found = BulkSource(get=answers.__getitem__).why_unpublished("o", "a", "v1.0.0")
    # Assert
    assert found == "the last release run failed at publish: U"


# EOF
