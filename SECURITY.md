# Security

Use the current development branch for fixes. This prerelease is designed for trusted local use. Do not expose the development server to the internet. Authentication, isolation of untrusted imports, TLS termination and shared rate limits would be needed for public deployment.

Report vulnerabilities privately through GitHub's private vulnerability reporting feature when available. Otherwise contact the owner privately or open an issue requesting a private channel without posting exploit details. Provide the revision, affected configuration, impact and a minimal reproduction with synthetic data.

Keep SEC contact information in the environment. Never upload databases, user-agent strings, private logs or access tokens. Treat filing HTML as untrusted input. Render only escaped text.

## Boundaries and controls

- The SEC transport accepts only HTTPS SEC data/archive endpoints and validates redirects; 403 or exhausted 429 retry budget causes a stop rather than attempts to evade throttling. Set a real authorized user agent locally; default three requests per second applies per client.
- SQLite values use bound parameters. User text is converted to bounded FTS expressions, not executable SQL. Filing and section payloads, candidate pools, comparison work and concurrent service reads are limited. Browser output uses escaped text and SEC-only source links.
- Snapshot and FAISS artifacts must be trusted local files. A checksum is not an authenticity signature; never load an unknown native index or expose an arbitrary path selector.
- Dependency checks cover the freshly resolved extras and locked browser dependency tree. They are point-in-time checks, not a penetration test or assurance of absence of vulnerabilities. See [release review](docs/release-readiness.md).
