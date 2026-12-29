# Security policy

## Report a vulnerability

Use [GitHub private vulnerability reporting](https://github.com/maharshi29/ShopSphere/security/advisories/new). Include the affected commit, impact and a minimal reproduction using synthetic data. Keep credentials, tokens, personal data and raw logs out of reports. Avoid public issues and pull requests for undisclosed problems.

Security fixes target the current `main` branch. Earlier snapshots have no separate support stream. This application is designed for a local demonstration with synthetic data.

## Local safeguards and limitations

* Use generated secrets only for development. The same root secret signs short-lived HS256 access tokens and derives a separate outbox encryption key. Plan key rotation with old-key decryption before changing it. Use independent managed secrets for commercial operation.
* Passwords use Argon2id. Session, verification, guest and reset secrets are random and stored by digest. Code delivery payloads use Fernet and are erased after delivery. The development inbox itself contains usable codes. Restrict access.
* The browser holds the access token in memory and sends it in the Authorization header. The storefront restricts scripts and styles to its own origin and blocks framing. Development API explorers load external assets and are exempt from this policy. Production mode disables the explorers and OpenAPI endpoint.
* The host allowlist defaults to localhost, 127.0.0.1 and the internal API service name. Set ALLOWED_HOSTS to a JSON array of trusted hostnames for other environments. Review TLS and proxy trust before any external deployment.
* Redis enforces per-account and per-client limits on sign-in and recovery. Guest cart creation, refresh and verification also require the limiter. Clients behind Nginx can share one host limit. Configure trusted proxy addresses before using client IPs for public traffic. Invalid logins perform Argon2 verification even for unknown accounts. Add edge traffic controls, MFA for operators and abuse monitoring before external use.
* Bound SQL parameters handle values. Input schemas reject extra fields. Prices come from PostgreSQL. Middleware rejects transfer-encoded bodies and large declared requests. Nginx enforces 2 MiB. File validation accepts a constrained PNG subset with dimension, CRC and bounded decompression checks. Profile photos require the owner's active session. Only images linked to non-archived products are public. Keep storage private. Replaced photos can remain on disk and need a retention and cleanup policy.
* Development bypasses include simulator and seeded users. Production mode blocks checkout, simulator and seeding. Never reuse a development database, broker, email service, demo password or uploads in production. Production mode alone is insufficient protection.
* Review role grants, SMTP security, TLS, database privileges, retention of address snapshots, logs, backups, dependency advisories and provider compliance. CI audits the locked Python dependencies including development tools. That check excludes container OS packages. No penetration test or compliance audit was performed.

## If credentials are exposed

Revoke or rotate the affected credentials promptly. Review account activity, access logs and GitHub security alerts. Removing a file from the latest commit leaves earlier copies in Git history. Coordinate any history cleanup with collaborators. Back up the database and handle pending encrypted mail before replacing the application secret. Never paste `.env` contents into a public discussion.
