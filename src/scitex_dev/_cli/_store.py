#!/usr/bin/env python3
"""CLI: ``scitex-dev store migrate`` -- the owner-side schema migration.

Thin click wrapper over :func:`scitex_dev.store.migrate_stores`. Runtime
``Store()`` opens never run DDL on tables they do not own; they raise
``StoreSchemaOutdatedError`` and name this command. A provisioning or deploy
step runs it once per release with the owner (migration) DSN.
"""

from __future__ import annotations

import importlib
import json

import click

from .._ecosystem.help_spec import CliHelp, Example, SpecCommand, SpecGroup


def load_schemas(spec: str) -> list:
    """Resolve ``--schema SPEC`` to store schemas.

    ``module:attr`` names a :class:`~scitex_dev.store.Schema`, or a callable
    returning one or an iterable of them (e.g.
    ``scitex_clew.tenant:tenant_schemas``). A bare name is looked up among
    the stores declared in the ``scitex_dev.store.plugins`` federation.
    """
    from ..store import Schema, StoreError, plugin_for

    if ":" not in spec:
        try:
            return [plugin_for(spec).schema]
        except StoreError as exc:
            raise click.BadParameter(str(exc), param_hint="--schema") from exc
    module_name, _, attr = spec.partition(":")
    try:
        value = importlib.import_module(module_name)
        for part in attr.split("."):
            value = getattr(value, part)
    except (ImportError, AttributeError) as exc:
        raise click.BadParameter(
            f"Cannot resolve {spec!r}: {exc}", param_hint="--schema"
        ) from exc
    if callable(value) and not isinstance(value, Schema):
        value = value()
    found = [value] if isinstance(value, Schema) else list(value)
    if not found or not all(isinstance(item, Schema) for item in found):
        raise click.BadParameter(
            f"{spec!r} must be a Schema, or a callable returning Schema(s).",
            param_hint="--schema",
        )
    return found


def register_store_commands(main_group):
    """Register the ``store`` group on the main CLI group."""

    @main_group.group(
        "store",
        cls=SpecGroup,
        help_spec=CliHelp(
            summary="Operate scitex-dev stores (owner-side schema migration).",
        ),
    )
    def store_group() -> None:
        pass

    @store_group.command(
        "migrate",
        cls=SpecCommand,
        help_spec=CliHelp(
            summary="Add newly declared fields to deployed stores, as their owner.",
            description=(
                "Runtime Store() opens never run DDL on tables they do not own; "
                "they raise StoreSchemaOutdatedError. Run this from provisioning "
                "or deploy with the owner/migration DSN: it adds missing "
                "optional declared fields, system columns and indexes in one "
                "transaction per store, and never creates tables (provision "
                "new stores instead). It waits at most 2 s for a lock, because "
                "every reader waits behind it; SCITEX_STORE_SCHEMA_LOCK_TIMEOUT_S "
                "sets another limit. A store without tables there is named and skipped. "
                "Exit status 1 when any store failed, or when none was there.",
            ),
            examples=(
                Example(
                    '{prog} store migrate --dsn "$OWNER_DSN" '
                    "--schema scitex_clew.tenant:tenant_schemas "
                    "--owner-role scitex_cloud_owner --all-namespaces",
                    "Migrate every hub tenant's Clew stores.",
                ),
                Example(
                    '{prog} store migrate --dsn "$OWNER_DSN" '
                    "--schema scitex_clew._claim._store:_CLAIMS_SCHEMA --dry-run",
                    "Report what the claims store in the DSN's schema lacks.",
                ),
            ),
        ),
    )
    @click.option(
        "--dsn",
        required=True,
        envvar="SCITEX_STORE_MIGRATION_DSN",
        help="Owner/migration DSN (env SCITEX_STORE_MIGRATION_DSN). Never a tenant login.",
    )
    @click.option(
        "--schema",
        "schema_specs",
        multiple=True,
        required=True,
        help="module:attr (a Schema or a callable returning Schema(s)), or a federation store name. Repeatable.",
    )
    @click.option(
        "--namespace",
        "namespaces",
        multiple=True,
        help="PostgreSQL schema holding the store. Repeatable. Default: the DSN's current schema.",
    )
    @click.option(
        "--all-namespaces",
        is_flag=True,
        help="Every namespace that holds each store (one per hub tenant).",
    )
    @click.option(
        "--owner-role",
        default=None,
        help="Role to SET ROLE to for the DDL (the tables' owner).",
    )
    @click.option(
        "--dry-run", is_flag=True, help="Report what is missing; change nothing."
    )
    @click.option(
        "--yes",
        "-y",
        is_flag=True,
        help="Accept confirmation prompts (none are issued; audit-cli conformance).",
    )
    @click.option("--json", "as_json", is_flag=True, help="Emit results as JSON.")
    def migrate_cmd(
        dsn: str,
        schema_specs: tuple[str, ...],
        namespaces: tuple[str, ...],
        all_namespaces: bool,
        owner_role: str | None,
        dry_run: bool,
        yes: bool,
        as_json: bool,
    ) -> None:
        del yes
        from ..store import StoreError, StoreTarget, migrate_stores

        if all_namespaces and namespaces:
            raise click.UsageError("Pass --namespace or --all-namespaces, not both.")
        try:
            target = StoreTarget.postgres(dsn, pkg="scitex_dev", name="migration")
        except ValueError as exc:
            raise click.BadParameter(str(exc), param_hint="--dsn") from exc
        schemas = [schema for spec in schema_specs for schema in load_schemas(spec)]
        try:
            results = migrate_stores(
                target,
                schemas,
                namespaces=list(namespaces) or None,
                all_namespaces=all_namespaces,
                owner_role=owner_role,
                dry_run=dry_run,
            )
        except StoreError as exc:
            raise click.ClickException(str(exc)) from exc
        if as_json:
            click.echo(
                json.dumps(
                    [
                        {
                            "schema": r.schema,
                            "namespace": r.namespace,
                            "applied": r.applied,
                            "dry_run": r.dry_run,
                            "current_before": r.before.current,
                            "missing_fields": list(r.before.missing_fields),
                            "missing_columns": list(r.before.missing_columns),
                            "missing_indexes": list(r.before.missing_indexes),
                            "absent": r.absent,
                            "error": r.error,
                        }
                        for r in results
                    ],
                    indent=2,
                )
            )
        else:
            for result in results:
                click.echo(result.describe())
            seen = {result.schema for result in results}
            for schema in schemas:
                if schema.name not in seen:
                    click.echo(f"absent   {schema.name}: it has no tables anywhere")
        found = [result for result in results if not result.absent]
        if not found:
            click.echo("no stores found", err=True)
        if any(not result.ok for result in found) or (results and not found):
            raise SystemExit(1)

    return store_group


# EOF
