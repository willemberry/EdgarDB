# Working on EdgarDB

- Run Python tests with `python3 -m unittest discover -s tests` and UI checks with `npm run build && npm test`.
- Edit web/app.ts and regenerate edgardb/static/app.js. Regenerate docs/openapi.json from edgardb.api.openapi when changing routes.
- Keep ingestion offline by default during tests. Do not run unrestricted archive imports.
- Preserve source accessions and explicit nulls. Check that a revision cannot leak through an earlier date cutoff.
- Keep generated databases, .env and contact information out of version control.
- Include the exact dataset and reproduction command when changing benchmark claims.
