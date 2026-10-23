# Threadline Backend

## Authentication integration

Threadline is an OAuth 2.0 resource server. Keycloak owns credentials, browser
sessions, password setup, and email verification; this API never receives or
stores a user password.

Swagger UI uses the public `threadline-swagger` client with Authorization Code
Flow and PKCE S256. Select **Authorize**, complete the Keycloak-hosted login,
and call protected routes with the resulting access token. The access token is
validated for its RS256 signature, issuer, audience, expiry, and subject.

An application client follows the same standard flow:

1. Generate a fresh PKCE verifier/challenge plus `state` and `nonce`.
2. Redirect the browser to
   `{KEYCLOAK_ISSUER}/protocol/openid-connect/auth` with client ID
   `threadline-swagger`, `response_type=code`, `scope=openid`, the registered
   redirect URI, and the S256 challenge.
3. Validate `state`, then exchange the returned code and verifier directly at
   `{KEYCLOAK_ISSUER}/protocol/openid-connect/token`.
4. Send the access token as `Authorization: Bearer <token>` and use
   `GET /api/v1/auth/me` to resolve the Keycloak subject to its stable local
   Threadline user ID.

This backend has no frontend session and deliberately has no password-login or
token-returning callback endpoint.

### Registration

`POST /api/v1/auth/register` accepts `username`, `email`, `first_name`, and
`last_name`. It creates an activation-pending Keycloak identity, persists its
subject locally, and asks Keycloak to email the `VERIFY_EMAIL` and
`UPDATE_PASSWORD` actions. Retrying the exact registration is safe after an
interruption while the account remains activation-pending. Active duplicate
accounts return `409`.

### Logout

`POST /api/v1/auth/logout` accepts the Keycloak refresh token in the JSON body.
The API submits it to Keycloak's OpenID Connect logout endpoint for the public
login client, ending only the session represented by that token. Clients must
then erase their access, refresh, and ID tokens locally.

Because API access tokens are self-contained JWTs, a token issued before logout
can remain cryptographically valid until its short expiry. Logout terminates the
Keycloak session and prevents further refresh; it does not maintain a backend
token deny-list.

### Project and SDK authorization

Human-facing project routes require a verified Keycloak access token and only
resolve projects owned by the corresponding local Threadline user. Missing,
foreign-owned, and legacy `NULL`-owned projects all return `404`.

SDK event and source-snapshot ingestion remains machine-to-machine and uses the
project ingestion key. Source-retrieval WebSocket clients send the same key in
the `X-Threadline-Ingestion-Key` header; the project claimed in their hello
message must match the key's project.
