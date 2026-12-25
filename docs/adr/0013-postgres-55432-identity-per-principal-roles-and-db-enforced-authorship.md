# ADR-0013 — Database identity: user domains, per-agent roles, DB-enforced authorship

**Status:** Proposed, design only. **This ADR grants no one permission to apply it.**
**Requested by:** operator, 2026-08-23
**Related:** ADR-0006 (one store per host)

The state of a particular installation (settings, roles, open points, order of
the migration) is not part of a public design. It is kept in private
operations notes.

---

## 1. What this design must satisfy

1. External connections are possible, but never open: every principal has its
   own key. Passwords use scram-sha-256, never `trust`.
2. Per-human and per-agent **roles**, not one shared login.
3. Row-level access control enforced **in the database**, not in client code.
4. Authorship recorded as a column: "who wrote this" must be queryable.
5. Credentials are kept where the operator of the database cannot read them.
6. An auditor can verify roles, privileges, connection origins and the log
   without our help.
7. Security **and** practicality: agents keep working throughout.

## 2. Three axes, not one

| axis | question | unit | attested by |
|---|---|---|---|
| **domain** | whose data is this? | user or shared group | the DB, via role membership |
| **actor** | who wrote this row? | agent, durable across runs | the DB, via `session_user` |
| **incarnation** | which host, spec, run? | one launch | nobody: self-declared |

Roles are a graph, not a tree: authenticate as the leaf, inherit the rights of
the group.

    alice                  (NOLOGIN: the domain of a user; grants live here)
      ├── alice__agent-a   (LOGIN: an agent acting for that user)
      ├── alice__agent-b   (LOGIN)
      └── alice__human     (LOGIN: the person)

- `session_user` is the leaf, so attribution is per agent. `pg_has_role()`
  answers the domain question, so visibility is per user.
- **A row's owner is a role name, not a person's name.** A shared dataset is a
  role that several users are members of; sharing is one `GRANT`, and no data
  moves. The cost: who can see a row takes a query, so the audit surface must
  ship that query.
- The run is carried as data: `application_name` is `<host>/<spec>/<run-id>`.
  It is self-declared and must never be reported as proof.
- Agents of the same user are **not isolated from each other**. Policies for
  direct messages and inboxes therefore use `session_user`, not the domain.
- Role names are unique in a cluster, so they are qualified: `<user>__<agent>`.

## 3. Principals and roles

| role | LOGIN | purpose |
|---|---|---|
| `scitex_owner` | no | owns the schema and every table; never used by an application |
| `scitex_cards` | no | group with the application's DML privileges: what a principal may do |
| `<user>`, `<group>` | no | domain: whose rows it may do it to |
| `<user>__<agent>`, `<user>__human` | yes | member of `scitex_cards` and of its domain |
| `svc_<name>` | yes | CI and services, usually with a narrower grant |
| `auditor` | yes | reads settings, catalog and audit log; no DML anywhere |

- No application role owns a table: row-level security does not apply to an
  owner unless `FORCE ROW LEVEL SECURITY` is set.
- No application role has `BYPASSRLS`.
- `auditor` is not a member of `scitex_cards`.

## 4. Authorship is derived by the database

```sql
ALTER TABLE tasks ADD COLUMN written_by name NOT NULL DEFAULT session_user;
```

The same on the comment, notification and message tables. `session_user`, not
`current_user`: `SET ROLE` changes the latter.

- `written_by`: who connected. Attested.
- `written_run`: which run, from `application_name`. Declared.
- `created_by`, `author`, `actor`: who the client says wrote it.
- `assignee`, `agent`: who owns the work.

Rows from before the change are **not** backfilled from `created_by`: that
would make an attested fact out of a declared one. They get the value
`'unattested'`.

## 5. Row-level access control

`ENABLE` and `FORCE ROW LEVEL SECURITY` on:

| table | policy |
|---|---|
| direct messages | only where `session_user` is a participant |
| notifications, inbox | only the own recipient row |
| tasks | read: members of the owner role; update: assignee, author or collaborator; delete: owner or a human role |
| comments | insert: any member of the domain; change: `written_by = session_user` |

Within one user's domain, tasks stay broadly readable: a design that locked the
shared board down would be secure and useless.

## 6. Transport, keys and audit

- TLS for every connection that is not loopback (`hostssl`).
- External principals also need a client certificate
  (`cert clientcert=verify-full`).
- Connections and disconnections are logged with user, database and
  `application_name`.
- `track_commit_timestamp` and `pgaudit` each have a date from which they
  record. That date is written down when they are switched on: the log must not
  imply coverage it does not have.
- Role separation is a boundary only when agents cannot reach the data files by
  another way. The database therefore runs under its own system account.

## 7. Migration

1. Create roles and grants; write the policies, not yet active.
2. Give each package its own role; activate the policies table by table. A
   package counts only after its processes have restarted: a changed setting is
   not a changed connection.
3. Take login and special rights from the old shared role.

**Done means step 3**, read back from `pg_roles`. After steps 1 and 2 nothing is
safer yet, because the old way still works. Step 3 needs a named owner and a
rehearsed way back.

A process that copies rows between hosts writes rows of many agents. It needs
its own narrow role and must keep the original author; it is not covered by the
roles above and has to be designed before step 3.
