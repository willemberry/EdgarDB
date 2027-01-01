# Release readiness: 1.0.0rc2

**Release candidate; stable release not approved.** Consolidated [draft PR #4](https://github.com/willemberry/EdgarDB/pull/4) retains the three prior engineering PRs' history. No default-branch push, merge, public package upload, or stable tag was performed. Automated engineering review is not independent human review.

## Current verification

## Follow-up evidence and limits

The [final observed summary](../research/final-summary.json) covers 60 CIKs, 5,230 genuine primary filings and 3,294,557 passages. The last batch's raw event log was lost when the workspace disconnected. The largest preserved event set covers [40 issuers](../research/expanded.json), 3,731 filings and 2,389,971 passages. The [first 20 issuers](../research/cohort.json) include historical XOM and have a [detailed reconciliation](../research/reconciliation.json). Six selected values matched. No population-wide numeric audit was performed.

Full FiQA covered 57,638 documents and 648 test topics. [Neural evaluation](../research/full/metrics.json), [Tantivy results](../research/full/tantivy.json), [paper](../research/PAPER.md) and [commands](../research/REPRODUCE.md) give the current scope. Historical experiments below retain their original results.

The two-hour fixed-corpus attempt was interrupted before the report was written. The longest documented completed soak remains 30 minutes. Inspect rejection counts in [the open-loop sweep](../research/scheduled.jsonl). A cap of 500 requests allowed only two active SQL readers.

Local checks reached 82 passing Python tests and 91% line coverage, plus Node integration, a fresh wheel installation, repeated migrations, index audit and Chromium on genuine Apple data. This occurred before the workspace disconnect. The revision UI was reconstructed through GitHub afterwards. Check final CI for the submitted build. Repeat the opt-in live browser test on the final checkout. The local snapshot restore passed on 1,273,521 passages. The first restore failed on disk exhaustion and left no published destination.

Remaining release gates include independent engineering review, temporal boundary verification, a completed fixed-size endurance run, reproducible final-corpus revalidation, SEC relevance adjudication and explicit maintainer approval. No stable tag or registry release.

## Historical RC2 verification

| Gate | Evidence/status |
|---|---|
| Integration and compatibility | Consolidated RC on dedicated branch; RC2 code commit `6fa3425943c817841cca8fb6b3963aad02b42520` passed [all six CI jobs](https://github.com/willemberry/EdgarDB/actions/runs/53057985779) (Python 3.10–3.14, build, browser, Docker, dependencies). Recheck CI for final PR HEAD. |
| Tests | 69 Python tests passed (including fault and regression cases), Node build/tests passed. Total line coverage 92%; store 96%, SEC 95%, finance 97%, research 96%, operations 97%, vectors 96%, admission 97%, API 96%; optional neural module 72%. Not branch coverage or exhaustive proof. |
| Packages | Locally built RC2 wheel and sdist; installed fresh wheel into isolated runtime, migrated twice, loaded demo, searched, audited index and passed pip check outside source tree. Docker verified by CI, not local Docker. |
| UI | Offline demo clearly identified. Genuine Apple database exercised using the Node DOM integration harness (financial history, search/filter, highlights, reader, links and comparison); local Chromium binary unavailable, packaged offline E2E passed on GitHub. Genuine-data live browser E2E still requires a local browser. |
| Retrieval | Actual pinned MiniLM with telemetry disabled and kernel network restriction; development/validation/test split; raw results, exact versus approximation, negative result retained. Restricted FiQA subset only. Full neural/SEC relevance gates remain open. BM25 recommended. |
| Performance | 1–250 mixed concurrent readers, paired admission comparison, repeat and 5-minute soak evidence. No observed errors under those workloads. 30-minute synthetic run completed on the RC2 baseline. See BENCHMARKS.md for RSS growth. |
| Financial integrity | 950 genuine filings, 612,412 passages, 20 Company Facts identities and 19 primary-document issuers. 6/6 selected values correspond to original primary filing rows; 41,724 fact observations audited, one impossible legacy date ordering retained in raw report. Read guard and normalization tests pass. XOM mapping and 1,000/1M targets remain open. See [BENCHMARKS.md](../BENCHMARKS.md). |
| Security | Dependency audit for freshly resolved extras (30 packages) and locked Node tree reported no known vulnerabilities. No secret committed; trusted local service only. Not a third-party audit. |
| Human review | Required; not performed or implied. |

## Adversarial technical findings

The following issues were identified by inspecting the code and exercising regression cases. Severity is relative to this local-first threat model.

| Severity | Finding and reproduction | Remediation / status |
|---|---|---|
| High | Open many simultaneous mixed vector, ranked and financial reads; throughput collapses and CPU work amplifies. | FIFO bounded service admission, explicit retryable response; reproduced at 100/250 readers. Direct CLI callers must coordinate concurrency. |
| High | Force a writer between two SELECTs in a compound financial/comparison operation; results can combine database vintages. | Shared nested read snapshot; race regression test. |
| High | Supply a non-SEC redirect or access-denial response to the SEC transport. | HTTPS destination allowlist on every redirect; stop on 403 or exhausted 429 retries, bounded backoff and archive path validation. Tests exercise hostile inputs without sending live attack traffic. |
| High | Change or publish partial native ANN artifacts, or race efSearch settings across threads. | Snapshot digest/coverage verification and guarded publication; serialized mutable HNSW configuration; process termination and corruption tests. Trust boundary remains: untrusted native artifacts prohibited. |
| High | Send excessive comparison text or oversized section data to the direct/API comparison path. | Passage, character and pair-work budgets; reject invalid requests, test limits. |
| High | Send contradictory accession/issuer, non-finite fact value, invalid fiscal date or filing provenance. | Validate fact values and dates, reject conflicting filing identity, transaction rollback and legacy date filter, exercised on a regression derived from the real-corpus anomaly; reconcile real statement lines separately. |
| Medium | A malicious or malformed source URL reaches renderer. | Escaped text and SEC-only source links; test malformed URLs and genuine links. |
| Medium | Access cutoff is interpreted as complete historical SEC knowledge. | Document filing-date versus database-vintage semantics; snapshot captures actual local state. No complete intraday or historical Company Facts reconstruction. |
| Medium | Neural results could be generalized from conditional sample to all SEC queries. | Explicit split/eligibility, raw and negative evidence; BM25 recommended. Full-corpus and SEC-label evaluation open. |
| Medium | Multi-worker deployments multiply in-process limits; no auth. | Limit deployment to trusted local use. Do not advertise multi-tenant/public deployment. |
| Medium | Local Chromium missing; native package results depend on runtime platform. | Packaged browser/Docker CI green for code commit; verify final HEAD and exercise live corpus in human review. |
| Open | Dedicated sustained performance, stronger neural coverage and independent security/release review. | Execute remaining gates before stable approval. |

No automated review can assert that all undiscovered high-severity defects are absent. High findings above were addressed with bounded scope; validate independently.

## Human reviewer checklist

- [ ] Inspect the final diff, commit ancestry of PRs #1–3, author attribution and required branch checks.
- [ ] Rebuild wheel/sdist, inspect package contents/license, verify hashes, clean install on supported systems, repeat schema migration on a backed-up pre-v2 database.
- [ ] Verify WAL snapshot/rollback on termination, index rebuild/verification, and failure recovery; evaluate concurrent reads/writes and 30-minute soak results and memory growth.
- [ ] Independently compare selected SEC filing tables to JSON provenance; check fiscal context, amendments, duplicated accessions, unavailable data, dates and sample labels.
- [ ] Reproduce FiQA splits, verify qrels eligibility, inspect per-query failures, test full-corpus and SEC-labeled retrieval before broad neural claims.
- [ ] Exercise actual live corpus in browser with search, filters, loading/empty/error states and comparison. Check keyboard/accessibility and deployment restrictions.
- [ ] Audit dependency and local trust boundaries, secrets, SQL injection, native artifacts, resource limits and path handling.
- [ ] Approve change log, release notes, limitations, and honest benchmark claims.

## Stable release procedure (maintainer only after gates and approval)

1. Fulfill outstanding evidence gates above; inspect final PR HEAD and CI. Request an independent human review and address any critical/high findings. Keep PR draft until ready.
2. Prepare a reviewed version-bump commit setting `pyproject.toml` and `CITATION.cff` to 1.0.0; finalize changelog, release notes, README and evidence links. Run `make check`, unit and browser tests, builds, audits and CI again.
3. With explicit maintainer approval, merge the consolidated PR. Close superseded PRs only after verifying their ancestry and preserving history.
4. From the approved, clean merge commit, run `python -m build`, install wheel in a fresh environment and validate smoke checks. Record artifact SHA-256 and build provenance. Create an annotated v1.0.0 tag on that commit and a GitHub release containing release notes, verified artifacts and hashes. Do not publish to a package registry unless separately authorized.
5. Record final release CI and artifact links. Do not claim production readiness for an authentication-free single-host research tool.

## Release notes draft

EdgarDB adds reproducible filing ingestion and financial source provenance, persistent ranked and vector retrieval, consistent historical snapshots, a local research UI, and bounded concurrent service reads. Optional pinned MiniLM/FAISS retrieval is experimental. It is not a multi-tenant service or a substitute for accounting audit. The [benchmark report](../BENCHMARKS.md) includes negative results and workload-specific caveats. See [architecture](../ARCHITECTURE.md), [API docs](api.md), [security](../SECURITY.md), and [changelog](../CHANGELOG.md).
