# `scitex_dev.store` — the ecosystem's store primitive

One backend-agnostic store that every SciTeX package builds on. Not for
tidiness: each hand-rolled reconciler is another chance to re-derive the
same data-loss bug, and this fleet has already paid for that one.

## The two guarantees

**Nothing is ever deleted.** There is no delete verb. `Store.hide()` sets a
flag; the row, its history and every value it ever held stay readable via
`include_hidden=True` and in the oplog. A deep-delete may exist one day as
an explicit, named operation — never as the default and never implicit.

**Reconciliation is directed replay, never set-difference.** Two stores
converge by replaying each other's ordered operation logs under a hard
`first_seq == cursor + 1` assertion. A log says what *happened*, never what
*exists*, so absence from it is not evidence of anything.

That second guarantee has an incident behind it: **three board wipes on
2026-07-19/21**, one replacing **2,159 live rows** with a 5-row temporary
document. (2026-07-30 is the date of the ADR that analysed them, not of the
event — searching for 07-30 finds the postmortem and misses the wipes.)
The mechanism, per scitex-cards' ruling: *"reconciling two stores treated
as PEERS, where absence in one is interpreted as deletion in the other."*
The invariant that follows: **"No code may delete a row because it is
absent from another store."**

## Layout

| File | Responsibility |
|---|---|
| `_target.py` | `StoreTarget`, `Backend` — which store, where |
| `_discovery.py` | `discover_stores` — what exists on this host, three-valued |
| `_policy.py` | `FieldPolicy`, `Schema`, `MergeRule`, `WriterPolicy` |
| `_row.py` | `Row` — the record crossing the boundary |
| `_hlc.py` | `HybridLogicalClock`, `HLC` — the ordering authority |
| `_oplog.py` | `OpEntry`, `assert_contiguous` — the log and its gap check |
| `_merge.py` | per-field merge; decides what is *presented*, never what exists |
| `_apply.py` | the fold local writes and replay SHARE |
| `_guards.py` | record keys, the optimistic lock, ownership checks |
| `_store.py` | `Store` — the write door, the batch, the oplog append |
| `_open.py` | how `Store()` opens: the bounded open, the lock-free fast path, the locked migration |
| `_provision.py` | privileged owner/default-ACL migration and read-only validation |
| `_schema_drift.py` | read-only drift observation; the runtime no-DDL-as-non-owner gate |
| `_migrate.py` | owner-side `migrate_store` / `migrate_stores` for deployed stores |
| `_read_door.py` | `ReadDoor` — `get` / `rows` / `search` / `count` / `tally` |
| `_query.py` | `Query`, `eq`/`gte`/`contains`/… — the search vocabulary |
| `_query_sql.py` | the only place a `Query` becomes SQL |
| `_replication.py` | `replay`, `pull`, `sync`, `outstanding` |
| `_identity.py` | `StoreIdentity` — "you are me" vs "you descend from me" |
| `_identity_state.py` | the `Store.identity` plumbing: mint the lineage, ask the instance |
| `_divergence.py` | `detect_divergence` — a fork PROVEN from the logs, never from absence |
| `federation/` | leaves declare a store; scitex-dev owns the machinery |
| `_dialect/` | Postgres — the one storage engine, per host on 55432 |

## How a leaf adopts a store

A leaf declares WHAT it stores and how its fields merge; it never resolves
WHERE the store is. Register a provider under the entry-point group
`scitex_dev.store.plugins`:

```toml
[project.entry-points."scitex_dev.store.plugins"]
scitex-cards = "scitex_cards._store_plugin:provide"
```

```python
from scitex_dev.store import StorePlugin, Schema, WriterPolicy

def provide() -> list[StorePlugin]:
    return [StorePlugin(name="cards", pkg="cards", schema=Schema.build(...),
                        writer_policy=WriterPolicy.MULTI_WRITER,
                        provider="scitex-cards")]
```

`discover_store_plugins()` aggregates every installed declaration and
`resolve_target(plugin)` says where it lives. Resolution is centralised
because per-consumer resolution is exactly what let one host reach two
Postgres instances that both answered to one `store_uuid` on 2026-08-11 —
404 cards on one, 146 on the other, every operation reporting success.

scitex-dev is a leaf here too: its own store (the status exchange ledger)
is merged through an INTERNAL provider, never an entry point, so discovery
never walks this package's metadata to find this package.

## Opening a store never hangs

`Store()` runs its whole open (connect, catalogue probes, advisory lock,
DDL) under an open deadline: `Store(open_timeout=)`, else
`SCITEX_STORE_OPEN_TIMEOUT_S`, default 60 s. When it expires, the running
statement is cancelled on the server and `StoreOpenTimeoutError` is raised.
`lock_timeout` (`SCITEX_STORE_SCHEMA_LOCK_TIMEOUT_S`, 15 s; 2 s in
`store migrate`) only bounds lock waits, so it cannot do this on its own. A store that is already current
opens with read-only probes and takes no advisory lock, so an open never
queues behind a migrator. A caller on a hot path, such as a save hook,
passes a short `open_timeout` and fails open.

## PostgreSQL ownership is a deployment boundary

Managed SciTeX databases declare `scitex_store_owner` and `scitex_rw`.
Physical Store tables belong to the owner role; application logins inherit
`SELECT`, `INSERT`, `UPDATE`, and `DELETE` through the writer role. Before a
new or changed Store is launched, an authorized migration identity runs
`provision_store_acl(target, schema)`. It transactionally normalizes existing
owners, creates or safely evolves the schema as the owner, sets the owner's
future-table default ACL, grants DML, and verifies the resulting catalogue.

`inspect_store_acl(target, schema)` performs the same final owner, grant, and
default-ACL checks without mutation. If managed roles exist and normal
`Store(...)` construction observes a need for DDL, it raises
`StoreProvisionError`; an application retry never creates shared tables under
whichever login happened to start first.

## Runtime opens never run DDL as a non-owner

When a package declares a new field, deployed stores lack its column. A
`Store(...)` open whose role OWNS the tables (a developer's local store)
still adds it, as before. An open whose role does not own them -- a hub
tenant login with `SELECT`/`INSERT`/`UPDATE` only -- now raises
`StoreSchemaOutdatedError` before any DDL is sent. The error names the
missing fields, columns and indexes, the owning role, and the command to
run. It subclasses both `StoreProvisionError` and `SchemaEvolutionError`.

There is no degraded mode that opens without the column: a store that
silently drops a declared field on write is worse than one that refuses.

The owner applies the change once, from provisioning or deploy:

```python
from scitex_dev.store import StoreTarget, migrate_stores

migrate_stores(
    StoreTarget.postgres(owner_dsn, pkg="deploy"),
    schemas,                      # e.g. scitex_clew.tenant.tenant_schemas()
    all_namespaces=True,          # every tenant namespace holding each store
    owner_role="scitex_cloud_owner",
)
```

```bash
scitex-dev store migrate --dsn "$OWNER_DSN" \
    --schema scitex_clew.tenant:tenant_schemas \
    --owner-role scitex_cloud_owner --all-namespaces [--dry-run] [--json]
```

`migrate_store` / `migrate_stores` add only optional declared fields, system
columns and indexes, in one transaction per store under the store's schema
lock, and verify the catalogue afterwards. They never create tables. A new
store needs grants and, for a tenant, row-level security, which
`provision_store_acl` / `provision_tenant_store` set up. The CLI exits 1 when
any store failed and continues with the others. A store that has no tables there
is reported as `absent` and is not a failure, unless none of the named stores is
there.

## Two places with no default, on purpose

**`FieldPolicy` has no default.** Every field states `kind`, `role`,
`required`, `merge` and `indexed`, or schema construction raises. The
dangerous one is `merge`: last-writer-wins on a field that should never
change discards history without a word, and immutability on a field that
legitimately moves makes every update after the first vanish. Neither
failure raises anything; both surface days later as "the data is wrong".

**`expected_revision` has no default.** Every write states
`NEW_RECORD`, an `int`, or the explicit `ANY_REVISION`. A bare row-level
update still loses updates when two writers touch the same field, so the
optimistic lock is required rather than offered — an optional safety belt
is worn by whoever least needs it. `rg ANY_REVISION` lists every place the
fleet has accepted lost-update risk.

## Ownership is not the replication key

`origin` — the node that **accepted** a write — numbers the oplog and
drives replay. `owner` is a domain field, and under `MULTI_WRITER` anyone
may change it.

This distinction is load-bearing. In the fleet's first consumer the owner
field is routinely mutated by non-owners: `reassign_task` rewrites it, any
agent comments on any card, and the operator resolves blocked cards from a
different host than the assignee. Keying replication on ownership would
make the operator's first resolve-from-elsewhere an illegal write.

`WriterPolicy.SINGLE_WRITER` remains available for stores that do have a
natural, stable owner. Replay correctness does not depend on the choice.

## The lizard-tail rule

A host severed from every other host keeps working. There is no
coordinator, no quorum and no primary: each host owns a complete local
store and writes without consulting anyone. Replication is something a host
does *with* a peer when one is reachable, never something it needs
*permission from* a peer to do.

Severance therefore degrades exactly one thing — how current this host's
copy of other hosts' data is. Hosts join by replaying from zero and leave
by going quiet; neither needs ceremony, and a departed host's rows survive
its departure. See `tests/scitex_dev/store/test_lizard_tail_host_survives_alone.py`.

## Import cost is a promise that is checked

Depending on this makes `scitex-dev` a hard runtime dependency of every
leaf that stores anything. The condition scitex-cards set, and this module
honours: importing it must not drag in the linter, CI, jobs, release or
ecosystem machinery. `tests/scitex_dev/store/test_import_cost.py` imports
the store in a subprocess and asserts those are absent from `sys.modules`.

If that test fails, make the import lighter. Do not shorten the list — a
gate loosened until it passes is a deleted gate that everyone still
believes in.

## Where the store lives

`host_store()` resolves in two steps, and neither is a remote host:

1. **`SCITEX_STORE_DSN`** when set. A deployment — a lab server, SciTeX
   Cloud, a fleet with a central primary — names its store here, in its own
   environment (shell profile, service unit, container spec).
2. Otherwise the **per-user local store**: a PostgreSQL cluster under
   `$SCITEX_DIR/store/local` (`~/.scitex/store/local`), reached only over a
   0700 UNIX socket, never TCP. It is created with `initdb` and started on
   the first connect, so `pip install scitex` followed by `@stx.session` and
   `clew verify` needs no configuration.

The local store needs PostgreSQL server binaries (`initdb`, `pg_ctl`). They
are found on `PATH`, in the Debian/Ubuntu, Homebrew and conda layouts, or in
the optional bundled wheel (`pip install 'scitex-dev[local-store]'`,
Python <= 3.12). Without them the first connect fails with a message naming
each option. Nothing ever falls back to a remote host, and a set but
unreachable `SCITEX_STORE_DSN` fails rather than falling through to the
local store.

A host that manages a node of a shared deployment (`~/.scitex/pg` exists) is
refused the local default: there, an unset `SCITEX_STORE_DSN` means a
process lost its configuration, and a private store would silently diverge.

The local server keeps running after the process exits. Stop it with
`pg_ctl -D ~/.scitex/store/local/pgdata stop`; delete that directory to
discard every record in it.

## Which server tests use

`scitex_dev.store.testing.writable_dsn()` never connects to the server in
`SCITEX_STORE_DSN`: that variable names a store with real records, and on a
host of a deployment every process has it. Tests get

1. the server in **`SCITEX_TEST_PG_DSN`**, when set. Setting it declares the
   server disposable. It must be on this machine (loopback or UNIX socket) and
   not on the ports of the managed store (55432, 55433); anything else raises
   before a connection.
2. otherwise a private throwaway cluster, started with `initdb`.

A CI workflow that starts a PostgreSQL service sets `SCITEX_TEST_PG_DSN` in the
same step. `GITHUB_ACTIONS` is no evidence of a disposable server, because a
self-hosted runner can also reach the managed store.

## Quick start

`host_store(pkg="cards")` resolves `SCITEX_STORE_DSN` when configured, then
the per-user local PostgreSQL store (see "Where the store lives" below). Use an explicitly configured, writable
example database or isolated schema for this example; it writes record `c1`.
The two quick starts are executed against a disposable PostgreSQL schema by
`tests/scitex_dev/store/test___init__.py`, including a reopen/read check.

```python
from scitex_dev.store import (
    FieldKind, FieldPolicy, FieldRole, MergeRule,
    NEW_RECORD, Schema, Store, WriterPolicy, host_store,
)

schema = Schema.build("cards", {
    "id": FieldPolicy(
        kind=FieldKind.TEXT, role=FieldRole.IDENTITY,
        required=True, merge=MergeRule.IMMUTABLE, indexed=False,
    ),
    "status": FieldPolicy(
        kind=FieldKind.TEXT, role=FieldRole.DATA,
        required=True, merge=MergeRule.LAST_WRITER_WINS, indexed=True,
    ),
})

store = Store(
    host_store(pkg="cards"),
    schema,
    node="example-node",
    writer_policy=WriterPolicy.MULTI_WRITER,
)
store.put({"id": "c1", "status": "open"}, expected_revision=NEW_RECORD)
```

To reconcile, first configure and open a second `Store` as `peer_store`.
Replay one direction and inspect its results:

```python
from scitex_dev.store import sync
for result in sync(store, peer_store):
    print(result.describe())
```

## Reading by criteria, not only by key

`get` answers about one key and `rows` returns everything. Between them sits
`search`, which takes an immutable `Query`:

```python
from scitex_dev.store import Query, contains, eq, gte

hits = store.search(
    Query()
    .matching("alzheimer eeg")          # full text, see below
    .where(eq("source", "openneuro"), gte("n_subjects", 20),
           contains("modalities", "eeg"))
    .ordered_by("downloads")            # DESC, NULLS LAST, total order
    .limited(50)
)
total = store.count(...)                # the whole set, ignoring the limit
per_source = store.tally("source")      # one grouped count
```

A query names **fields, never SQL**, and every field it names is checked
against the schema before a statement is built — so a typo raises instead of
returning nothing, and nothing a caller types reaches an identifier position.

Full text is declared on the schema, once:

```python
Schema.build("catalog", fields, text_search=("name", "readme", "tasks"))
```

The store's GIN index and the query's match expression are generated from
that one list. They have to be character-identical: an expression index that
differs from its query is silently never used, the planner reports nothing,
and the only symptom is that search got slow.

The query language is PostgreSQL's `websearch_to_tsquery` — bare words AND,
`"quoted phrases"` are phrases, `or` disjoins, `-` negates, and malformed
input matches nothing rather than raising, because the text came from a
person.

**Why this is here and not in each consumer.** scitex-dataset kept a private
full-text index of its catalogue — a second storage engine, a second schema,
a second home for fleet data — because this surface did not exist. Its
absence is what made the private index look reasonable.

## Related

- `_skills/general/01_ecosystem/21_dot-scitex-roots-and-resolution.md` — the two
  `.scitex/<pkg-short>/` roots and how a path resolves. Note `runtime/` holds
  regenerable local state only: state itself lives in PostgreSQL on 55432, and
  a `.db` file there is a violation rather than a shard.
- scitex-cards ADR-0016 — the wipes, the mechanism and the ruling.
