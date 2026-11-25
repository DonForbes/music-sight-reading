# Sight Reading API

The backend (`backend/sight_reading/api.py`, FastAPI) exposes a JSON REST API under `/api`. The
UI is its only client. The full Swagger / OpenAPI 3.1 specification is in
[`openapi.yaml`](openapi.yaml).

## What it does

The API lets a user:

1. **Sign in** with a username and password (a new username creates an account) or with Google.
2. **Choose practice settings**: how many questions, which range of notes, whether to use key
   signatures with sharps or flats, the exam grade, and timeouts.
3. **Take a test**: start one, get every note up front, then answer them one at a time. Each
   answer is marked straight away, and the last one returns the test's result.
4. **Review progress**: accuracy and average answer time over time.

Each user is a long-running Temporal workflow (`UserWorkflow`). Every `/api/me` endpoint is a
thin wrapper over a workflow query (reads) or update (writes), so the workflow holds all of a
user's state. The API process stays stateless apart from the session cookie and an in-memory
sign-in rate limiter.

## Endpoints

| Method | Path | Auth | Description | Workflow call |
|---|---|---|---|---|
| GET | `/api/healthz` | - | Health check of the backend and its Temporal worker | - |
| GET | `/api/auth/config` | - | Sign-in options (Google enabled? minimum password length) | - |
| POST | `/api/auth/password` | - | Sign in, or register a new username | `password_challenge`, then `register_password` or `record_password_attempt` |
| POST | `/api/auth/guest` | - | Sign in as this device's guest, creating the guest account if needed | `login` |
| GET | `/api/auth/google/login` | - | Redirect the browser to Google | - |
| GET | `/api/auth/google/callback` | - | Google's return URL; signs in and redirects to `/` | `login` |
| POST | `/api/auth/logout` | - | Clear the session cookie | - |
| GET | `/api/me` | cookie | Current user's profile and settings | `get_profile` (query) |
| GET | `/api/me/settings` | cookie | Get practice settings | `get_settings` (query) |
| PUT | `/api/me/settings` | cookie | Replace practice settings | `update_settings` |
| POST | `/api/me/tests` | cookie | Start a test (abandons any test in progress) | `start_test` |
| POST | `/api/me/tests/{testId}/answers` | cookie | Answer the next question | `submit_answer` |
| POST | `/api/me/tests/{testId}/abandon` | cookie | End a test early | `abandon_test` |
| GET | `/api/me/history` | cookie | Accuracy and speed over time | `get_history` (query) |
| GET | `/api/me/summary` | cookie | Totals, averages and daily practice streaks | `get_summary` (query) |

## Authentication

Every sign-in method sets a signed session cookie, `sight_reading_session`, which holds the
user's workflow ID. The cookie is `HttpOnly` and `SameSite=Lax`, and lasts 24 hours from signing in by default.
Endpoints under `/api/me` return `401` without it.

- **Password**: the API hashes the password with argon2id itself, so the password never
  reaches Temporal. A successful sign-in also sets `sight_reading_username` (the URL-encoded
  username, 30 days, readable by the UI) so the sign-in screen can fill it in. Sign-ins are limited per client IP (10 per minute by default), and 10 wrong
  passwords in a row lock the account for 10 minutes (`423`).
- **Google**: OAuth 2.0 / OpenID Connect. It needs a verified email and, optionally, an email
  on the `GOOGLE_ALLOWED_EMAILS` list. Failures redirect to `/?login_error=<message>`.
- **Guest**: the UI sends a random device ID (32 lower-case hex characters, kept in local
  storage); the account is the workflow `sight-reading-guest-<deviceId>`. Guests' history
  retention is fixed at 2 days (48 hours). Shares the per-IP rate limit with password sign-in.

```mermaid
sequenceDiagram
    participant UI
    participant API
    participant WF as UserWorkflow
    UI->>API: POST /api/auth/password {userName, password}
    API->>WF: update-with-start password_challenge
    WF-->>API: stored hash (or none), lockout
    alt new username
        API->>WF: register_password(hash)
    else existing username
        API->>WF: record_password_attempt(matched?)
    end
    WF-->>API: LoginResult
    API-->>UI: 200 LoginResult + Set-Cookie
```

## Taking a test

```mermaid
sequenceDiagram
    participant UI
    participant API
    UI->>API: POST /api/me/tests
    API-->>UI: TestSession {testId, questions[0..n-1]}
    loop each question, in order
        UI->>API: POST /api/me/tests/{testId}/answers {questionIndex, answer, elapsedMs}
        API-->>UI: AnswerResult {correct, correctAnswer, testComplete}
    end
    Note over UI,API: the last AnswerResult includes the TestResult
```

- Answers must arrive in order; anything else returns `409`.
- A test times out if no answer arrives within `questionTimeoutSeconds` (outcome `timed_out`).
- An abandoned or timed-out test with one answer or fewer is not recorded in history.
- Each recorded test also updates the practice summary (`GET /api/me/summary`). `POST /api/me/tests`
  takes an optional `{utcOffsetMinutes}` so streak days follow the player's local time.

## Errors

Errors are JSON `{"detail": "<message>"}`, apart from body validation errors, which use
FastAPI's `{"detail": [{loc, msg, type}, ...]}`.

| Status | Meaning |
|---|---|
| 401 | Not signed in, or wrong password |
| 404 | The account's workflow has ended after inactivity (the cookie is cleared), or Google sign-in is not configured |
| 409 | A workflow update was rejected: test not in progress, an answer out of order, or a username just taken |
| 422 | Invalid request body |
| 423 | Account locked after too many wrong passwords |
| 429 | Too many sign-in attempts from this IP (see `Retry-After`) |
| 502 | Temporal is unreachable or returned an error |
| 503 | The embedded Temporal worker has stopped (`/api/healthz` only) |

## Viewing the spec

- Paste `openapi.yaml` into <https://editor.swagger.io>, or run Swagger UI locally:

  ```sh
  docker run --rm -p 8081:8080 -e SWAGGER_JSON=/spec/openapi.yaml \
    -v "$PWD/docs/api:/spec" swaggerapi/swagger-ui
  ```

  then open <http://localhost:8081>.
- FastAPI also serves an interactive spec generated from the code at `/docs` on the backend
  (port 8000). nginx only forwards `/api/`, so `/docs` is reachable only on the backend directly.
  That spec has the same paths and schemas but without these descriptions.

Keep `openapi.yaml` in step with `api.py` and `models.py` when endpoints change. To compare the
two, dump the generated spec:

```sh
cd backend && uv run python -c "import json; from sight_reading.api import app; print(json.dumps(app.openapi(), indent=2))"
```
