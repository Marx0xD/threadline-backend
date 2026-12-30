# Threadline Backend

Run the API and its background workers with Python 3.14, PostgreSQL with the
`vector` extension available, Redis, and Keycloak.

## Installation

From the repository root, create a virtual environment and install the pinned
dependencies. The Git settings below let pip fetch the pinned Source CLI
dependency from GitHub over HTTPS.

~~~bash
python3.14 -m venv .venv
source .venv/bin/activate
GIT_CONFIG_COUNT=1 \
  GIT_CONFIG_KEY_0=url.https://github.com/.insteadOf \
  GIT_CONFIG_VALUE_0=ssh://git@github.com/ \
  python -m pip install -r requirements.txt
cp .env.example .env
~~~

## Configuration and migrations

- Set `DATABASE_URL` to your PostgreSQL database using the `postgresql+asyncpg`
  driver. The migrations enable `vector`. Give the migration role permission
  to create the extension or have a database administrator enable it first.
- Set `REDIS_URL` for worker queues and realtime updates. Set
  `THREADLINE_INGESTION_KEY_SECRET` to a locally generated, stable random secret.
- Set the `KEYCLOAK_*` values to match your realm and its JWKS endpoint. Include
  the configured audience in access tokens. Use a confidential admin client
  with a service account that can manage realm users. Register
  `http://localhost:8000/docs/oauth2-redirect` and `http://localhost:8000` as the
  redirect URI and web origin for the public Swagger client.
- Set `THREADLINE_AI_PROVIDER`, `THREADLINE_AI_MODEL`, and
  `THREADLINE_AI_API_KEY` to use the AI interaction routes.

Run migrations from the repository root with the virtual environment active.

~~~bash
alembic upgrade head
~~~

## Start the API and workers

Run the API and Taskiq in separate terminals from the repository root, with
the same virtual environment and `.env` in both.

~~~bash
uvicorn app.main:app --port 8000
~~~

~~~bash
taskiq worker app.workers.broker:broker app.workers.reconstruction_worker app.workers.indexing_worker
~~~

Open Swagger UI at `http://localhost:8000/docs`.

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

## Threadline repositories

- [Backend](https://github.com/Marx0xD/threadline-backend)
- [Python SDK](https://github.com/Marx0xD/threadline-python-sdk)
- [Client](https://github.com/Marx0xD/threadline-client)
- [Source CLI](https://github.com/Marx0xD/threadline-source)
- [Demo application](https://github.com/Marx0xD/threadline-demo-test-app)
