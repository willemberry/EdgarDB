# Database schema

The ordered SQL migrations [001.sql](../edgardb/001.sql) and [002.sql](../edgardb/002.sql) are authoritative. `PRAGMA user_version` is 2.

| Table | Identity and purpose |
|---|---|
| company | ticker primary key; CIK index, issuer name, SIC/industry |
| filing | accession primary key; CIK, form, filed/report dates, SEC URL, content digest, sample flag, ingestion timestamp |
| passage | integer primary key, filing reference with cascading delete, section and normalized text |
| corpus | FTS5 external-content index on section/body; keyed by passage ID, maintained by insert, update and delete triggers |
| fact | composite key (CIK, metric, unit, start, end, accession, concept); source, filed date, value stored as text, mapping priority |
| checkpoint | CIK primary key, last checked and filed dates |
| passage_vector | passage foreign key with cascading delete, fixed model identity, 1,024-byte float32 embedding |

Indexes support issuer history, filing-date lookup, passage lookup and financial vintage filtering. The fact table is WITHOUT ROWID. Observations may refer to accessions outside a bounded download; these are not broken foreign keys, because Company Facts is independently sourced. Reconcile accession, date, unit and context before accepting a particular value.

Migration 2 adds the vector table and a passage-update trigger that invalidates an embedding when its text changes. Reopening the same database is idempotent. Backup using SQLite's backup API, not file copy of an active WAL database. Snapshot/ANN manifests and index files are not SQLite tables; their trusted local storage and validation are described in [advanced infrastructure](advanced.md).

Optional additive tables are created on use. issuer_interval holds manually validated inclusive ticker intervals. fact_history retains distinct accession/context/value observations with first_seen. source_version records decoded text digest, acceptance, optional public timestamp with evidence, and UTC observation time in the same transaction as filing persistence. No historical timestamps are fabricated on migration. These extensions are absent from older snapshots. Snapshot hashes cover the entire SQLite file, while the legacy count manifest lists core tables only.
