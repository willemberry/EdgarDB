# Security

Use the current development branch for fixes. This prerelease is designed for trusted local use. Do not expose the development server to the internet. Authentication, isolation of untrusted imports, TLS termination and shared rate limits would be needed for public deployment.

Report vulnerabilities privately through GitHub's private vulnerability reporting feature when available. Otherwise contact the owner privately or open an issue requesting a private channel without posting exploit details. Provide the revision, affected configuration, impact and a minimal reproduction with synthetic data.

Keep SEC contact information in the environment. Never upload databases, user-agent strings, private logs or access tokens. Treat filing HTML as untrusted input. Render only escaped text.
