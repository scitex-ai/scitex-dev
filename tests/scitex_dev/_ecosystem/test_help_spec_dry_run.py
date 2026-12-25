"""An explicit ``--dry-run`` wins over ``--yes`` in every command of the CLI."""

from __future__ import annotations

import click


def _commands_with_dry_run_and_yes():
    """(path, command) for each command of the CLI that has both options."""
    from scitex_dev._cli import main

    found = []

    def walk(command, path):
        flags = {o for p in command.params for o in p.opts + p.secondary_opts}
        if {"--dry-run", "--yes"} <= flags:
            found.append((" ".join(path), command))
        if isinstance(command, click.Group):
            ctx = click.Context(command)
            for name in command.list_commands(ctx):
                walk(command.get_command(ctx, name), [*path, name])

    walk(main, [])
    return found


def _yes_after(command, argv):
    """What the callback of ``command`` would get for ``--yes``."""
    # resilient_parsing: required arguments may be missing, nothing runs.
    ctx = command.make_context("cmd", list(argv), resilient_parsing=True)
    name = next(p.name for p in command.params if "--yes" in p.opts)
    return ctx.params[name]


def test_the_walk_over_the_cli_finds_the_commands():
    # Arrange
    known = {"ecosystem clean-root", "ecosystem checkout", "ecosystem clone"}
    # Act
    found = {path for path, _command in _commands_with_dry_run_and_yes()}
    # Assert
    assert known <= found


def test_dry_run_wins_over_yes_in_every_command_of_the_cli():
    # Arrange
    orders = (["--dry-run", "--yes"], ["--yes", "--dry-run"])
    # Act
    acting = [
        path
        for path, command in _commands_with_dry_run_and_yes()
        if any(_yes_after(command, argv) for argv in orders)
    ]
    # Assert
    assert acting == [], "build these with cls=SpecCommand"


def test_yes_alone_leaves_a_preview_that_is_only_the_default():
    # Arrange
    commands = dict(_commands_with_dry_run_and_yes())
    # Act
    yes = _yes_after(commands["ecosystem clean-root"], ["--yes"])
    # Assert
    assert yes is True


def test_apply_together_with_yes_is_not_taken_for_a_dry_run():
    # Arrange
    commands = dict(_commands_with_dry_run_and_yes())
    # Act
    yes = _yes_after(commands["ecosystem apply-freshness-gc"], ["--apply", "--yes"])
    # Assert
    assert yes is True
