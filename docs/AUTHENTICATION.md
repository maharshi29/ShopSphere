# Identity walkthrough

```mermaid
sequenceDiagram
 participant C as Customer
 participant A as API
 participant D as PostgreSQL
 participant W as Mail worker
 C->>A: Register email and password
 A->>D: Store Argon2id hash, code digest and encrypted outbox
 W->>D: Lock due row
 W-->>C: Deliver code via Mailpit
 C->>A: Submit verification code
 A->>D: Delete valid code and verify user
 C->>A: Sign in
 A->>D: Check role, account and password
 A-->>C: Access JWT and opaque refresh token
 C->>A: Refresh with token
 A->>D: Lock session and replace digest
 A-->>C: New pair
 C->>A: Log out
 A->>D: Revoke session
```

Email is lowercased. Passwords are 10–128 characters with surrounding whitespace stripped by the input model. Hash work goes to a thread. Access lasts 15 minutes. The JWT includes subject, purpose, session, issuer, audience, issuance and expiry. Each authenticated request rechecks the active account and session. Refresh is valid within a fixed 30-day session. A rotated secret cannot be reused. Earlier access tokens still work until expiry or session revocation. The app does not revoke an entire family on one replay.

POST auth/forgot returns an accepted acknowledgement. Use the emailed token and a new password at auth/reset within 30 minutes. Password changes revoke all sessions. GET users/sessions lists recent session IDs. DELETE users/sessions/{sid} revokes one. The static demo deliberately keeps only the access token in memory. API clients can use auth/refresh directly with a JSON token field.
