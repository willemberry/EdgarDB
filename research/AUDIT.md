# Automated engineering audit

Baseline 55752b3, integrated PR 4. Branch inventory included main and the three preceding engineering branches. No stable GitHub release at inspection. This is an automated review, with no independent sign-off.

| Priority | Reproduction or risk | Action and residual risk |
|---|---|---|
| High | Default financial cutoff is a date. Treating it as a timestamp can leak same-day news. | Added source-version recording and separate publication and observation predicates. Ordinary statements remain filing-date based. Strict observation reconstruction needs supported publication events and frozen data. |
| High | Reassign a ticker after a merger. A current ticker query can select the wrong issuer. | Require reviewed intervals for historical resolution. Verified the historical XOM selection on real ingestion. SDK uses current ticker unless the caller explicitly resolves identity separately. |
| High | The previous soak stored all latency tuples and opened a connection per reader. RSS and query rate confounded workload size, queueing and retention. | Added process-isolated memory runs and open-loop bounded histograms. The old implementation is preserved for reproduction. |
| High | Retry exhaustion on non-429 transient failures could allow later work to continue. | Latch client denial and stop the cohort when the retry budget expires. Only one client may fetch at a time. Per-process locks cannot control other hosts. |
| Medium | SHA-256 on normalized passages could be mistaken for an original-file checksum. | New source digest covers decoded UTF-8, separate from parsed data. It cannot prove byte-level fidelity. |
| Medium | The previous browser check selected arbitrary recent accessions in comparison. | Successful live workflow verifies rendering, not financial interpretation or annual-period equivalence. |
| Medium | Pilot scores over six preselected rows do not predict financial research quality. | Separate unjudged candidate pairs from evaluated rows. Preserve weak label disclosure. |
| Medium | Native vector artifacts and the local service require trusted operators. | Keep loopback deployment, never load untrusted FAISS files and do not run an unauthenticated public demo. |
| Medium | Latest source tables are additive and created lazily. | Snapshot file digest covers them, but core count verification does not enumerate optional tables. Review schema evolution before a stable release. |

The scheduled harness has two reader connections. A 500-request cap is not 500 parallel SQL executions. Check losses before quoting throughput. FTS and Tantivy comparisons use equal text but lack production filtering, joins, network time and exact counts. No evidence yet justifies maintaining a second authoritative index or a custom Rust extension.

## Independent review gate

- [ ] Confirm tested SHA and repeat installation, migration and crash tests in a clean environment.
- [ ] Verify historical identity evidence, public-time boundaries, correction ordering and unknown availability.
- [ ] Validate SEC source manifests and period/unit choices against original filings.
- [ ] Repeat latency and memory experiments on isolated hardware, including dropped demand.
- [ ] Independently grade the frozen pairs, resolve disagreements and inspect near-duplicate families.
- [ ] Check API, MCP, browser, security and licensing boundaries. Record reviewer, date, findings and remediation.
- [ ] Require explicit owner authorization before merging or tagging.
