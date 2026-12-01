# Music Sight Reading

A sight-reading trainer for music students: a note is drawn on the grand staff, the student names it, and every answer is timed. Results are kept over time so accuracy and speed can be charted.

All data lives in [Temporal](https://temporal.io) workflows: one long-running workflow per user. There is no database.

See [docs/specification.md](docs/specification.md) for the requirements and [docs/architecture.html](docs/architecture.html) for an interactive architecture diagram.

## Components

| Path           | What it is                                                                                                                                                                |
| -------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `backend/`     | Python 3.13 service: the Temporal worker and a FastAPI REST API in one process. All of the UI's Temporal calls happen here.                                                |
| `composer/`    | Python 3.13 Temporal worker that writes short piano sight-reading pieces as MusicXML with a [Pydantic AI](https://ai.pydantic.dev/) agent. See [Composer](#composer). |
| `ui/`          | React + TypeScript (Vite) single-page app, served by unprivileged nginx. Single notes are drawn with [VexFlow](https://www.vexflow.com/), sight-reading pieces with [Verovio](https://www.verovio.org). nginx proxies `/api` to the backend. |
| `compose.yaml` | Local stack: backend and UI, plus an optional Temporal dev server (data persisted to a volume).                                                                           |
| `temporal.toml` | Temporal connection and auth profiles for the backend (SDK environment configuration).                                                                                 |
| `k8s/`         | Kustomize manifests for Kubernetes behind a Traefik ingress controller: `base/` (committed), `local/` (git-ignored overlay with your Temporal settings and credentials), `optional/temporal-dev` (a throw-away Temporal dev server). |

## Run it locally (Docker Compose)

With a local Temporal dev server:

```bash
docker compose --profile local-temporal up -d --build --wait
```

- App: <http://localhost:8080>
- Temporal Web UI: <http://localhost:8233> (each user is a workflow called `sight-reading-<username>`, or `sight-reading-google@<hash of the email>` for Google accounts)

If a port is already in use (for example by another local Temporal server), override the host ports:

```bash
APP_PORT=18080 TEMPORAL_PORT=17233 TEMPORAL_UI_PORT=18233 docker compose --profile local-temporal up -d --build --wait
```

### Use an existing Temporal service

The backend reads its Temporal address, namespace and credentials from a `temporal.toml` file ([Temporal environment configuration](https://docs.temporal.io/develop/environment-configuration)). The repository's `temporal.toml` has only the `local` profile and commented templates. Keep credentials out of the repository: add a profile to a file elsewhere, such as the Temporal CLI's `~/.config/temporalio/temporal.toml`:

```toml
[profile.cloud]
address = "<region>.<cloud_provider>.api.temporal.io:7233"
namespace = "<namespace>.<account>"
api_key = "<api key>"
```

Then start the stack without the dev server, pointing at that file and profile (or set them in a `.env` file; copy `.env.example`):

```bash
TEMPORAL_CONFIG=~/.config/temporalio/temporal.toml TEMPORAL_PROFILE=cloud docker compose up -d --build --wait
```

For mTLS, use `[profile.<name>.tls]` with `client_cert_data` / `client_key_data`. The file is mounted into the container, so cert file paths would have to exist there.

`docker compose down` keeps the data; `docker compose down -v` wipes it.

### Sign-in

Users sign in with a username and password, or with Google; see [Login in the specification](docs/specification.md#login). The settings live in `.env` (see `.env.example`):

- `SESSION_SECRET`: set it (`openssl rand -base64 32`) so sign-ins survive a backend restart.
- `LOGIN_RATE_LIMIT_ATTEMPTS` / `LOGIN_RATE_LIMIT_WINDOW_SECONDS`: password attempts allowed per client IP per window (default 10 per 60 seconds; 0 disables the limit).
- `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` / `GOOGLE_ID_SECRET`: turn on "Sign in with Google". `GOOGLE_ID_SECRET` (`openssl rand -base64 32`) keys the hash of each user's email that names their workflow; never change it, or every Google user loses their account. In the [Google Cloud console](https://console.cloud.google.com/apis/credentials):
  - Configure the OAuth consent screen. In Testing mode, add your accounts as test users.
  - Create an OAuth client of type *Web application* with the redirect URI `http://localhost:8080/api/auth/google/callback`. Add your deployed host's `/api/auth/google/callback` URI too.
  - Optionally restrict Google sign-in to specific emails with `GOOGLE_ALLOWED_EMAILS`.

### Install as an app (PWA)

The UI is a Progressive Web App, so browsers offer to install it ("Install app" in Chrome or Edge; *Share → Add to Home Screen* on iOS). A service worker caches only the app shell, so the app opens quickly. Practising still needs a connection, because the backend picks the notes and scores the answers. Nothing under `/api` is cached. After a deploy, open copies of the app show a "new version available" banner and reload only when the user clicks it, so a test is never interrupted. Service workers need HTTPS, except on `localhost`. The service worker is only built by `pnpm build`, not `pnpm dev`.

The icons in `ui/public/` are generated from `logo.svg`. Regenerate them after changing the logo with `cd ui && pnpm generate-pwa-assets`.

## Develop with hot reload

Run Temporal from Compose, then the backend and the UI on the host:

```bash
docker compose --profile local-temporal up -d temporal

# backend: restarts the API and worker when code changes
cd backend
uv sync
TEMPORAL_ADDRESS=localhost:7233 uv run uvicorn sight_reading.api:app --reload --port 8000

# UI: Vite HMR on http://localhost:5173, proxying /api to localhost:8000 (override with API_URL)
cd ui
pnpm install
pnpm dev
```

### Tests

```bash
cd backend && uv run pytest     # note picking, summaries, workflow and tune tests (time-skipping test server, a local dev server for listings, replay check)
cd composer && uv run pytest    # MusicXML checks, the agent, and the durable piece workflow against a scripted model
cd ui && pnpm lint && pnpm test && pnpm build   # pitch conversion and note-detection tests (vitest)
```

## Deploy to Kubernetes

1. Images are built by GitHub Actions (`.github/workflows/images.yaml`) on every push to `main` and pushed to GHCR as `ghcr.io/donforbes/music-sight-reading/sight-reading-{backend,composer,ui}`, tagged `latest` and `sha-<short commit>`. A `v1.2.3` git tag also publishes `1.2.3`. `k8s/base/kustomization.yaml` deploys `latest`; pin a build with:
   ```bash
   cd k8s/base
   kustomize edit set image sight-reading-backend=ghcr.io/donforbes/music-sight-reading/sight-reading-backend:sha-abc1234
   kustomize edit set image sight-reading-ui=ghcr.io/donforbes/music-sight-reading/sight-reading-ui:sha-abc1234
   ```
2. The packages are private, so give the cluster a pull secret, using a personal access token with `read:packages`:
   ```bash
   kubectl create namespace sight-reading
   kubectl -n sight-reading create secret docker-registry ghcr-pull \
     --docker-server=ghcr.io --docker-username=<github-user> --docker-password=<token>
   ```
3. Configure the Temporal connection in the `k8s/local` overlay. It holds your settings and credentials and is git-ignored, apart from its `*.example` templates. Create it from the templates:
   ```bash
   make k8s-init   # copies k8s/local/*.example, never overwrites existing files
   ```
   The backend reads the settings and credentials as `TEMPORAL_*` environment variables ([Temporal environment configuration](https://docs.temporal.io/develop/environment-configuration)).

   **Settings.** In `k8s/local/temporal.env`, keep the block for your Temporal service. These values are merged over the defaults in `k8s/base/backend-config.env` to make the `backend-config` ConfigMap:

   | Temporal service                                 | `TEMPORAL_ADDRESS`                                      | `TEMPORAL_NAMESPACE`     | Secret                  |
   | ------------------------------------------------ | ------------------------------------------------------- | ------------------------ | ----------------------- |
   | Self-hosted in the cluster (default)             | `temporal-frontend.temporal.svc.cluster.local:7233`     | `default`                | none                    |
   | Dev server from `k8s/optional/temporal-dev`      | `temporal-dev.sight-reading.svc.cluster.local:7233`     | `default`                | none                    |
   | Temporal Cloud with an API key                   | `<region>.<cloud_provider>.api.temporal.io:7233`        | `<namespace>.<account>`  | `temporal-credentials`  |
   | Temporal Cloud or secured self-hosted with mTLS  | `<namespace>.<account>.tmprl.cloud:7233`                | `<namespace>.<account>`  | `temporal-tls`          |

   **Credentials.** If your option in the table needs a Secret, uncomment its `secretGenerator` entry in `k8s/local/kustomization.yaml`:

   - API key: put the key in `k8s/local/temporal-secret.env` as `TEMPORAL_API_KEY=<api key>`. TLS is enabled automatically.
   - mTLS: copy the client certificate and key to `k8s/local/tls.crt` and `k8s/local/tls.key`. They are mounted at `/etc/temporal/tls`. Uncomment `TEMPORAL_TLS_CLIENT_CERT_PATH` and `TEMPORAL_TLS_CLIENT_KEY_PATH` in `temporal.env`. For a self-hosted server with a private CA, also add `ca.crt`, both in the generator's file list and as `TEMPORAL_TLS_SERVER_CA_CERT_PATH`.

   **Sign-in.**
   - `make k8s-init` creates `k8s/local/auth-secret.env` with a generated `SESSION_SECRET` and `GOOGLE_ID_SECRET` (and adds any that are missing from an existing file). It becomes the `sight-reading-auth` Secret, shared by all backend replicas.
   - To offer Google sign-in, add `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` there, and optionally `GOOGLE_ALLOWED_EMAILS`.
   - The public URL (`PUBLIC_BASE_URL`), the HTTPS-only cookie and the rate limit are in `k8s/base/backend-config.env`. Override them in `temporal.env`.

   **Composer.** Put the API key for the composer's model provider in `k8s/local/llm-secret.env` (`ANTHROPIC_API_KEY` or `OPENAI_API_KEY`). It becomes the `composer-llm` Secret. The model is `COMPOSER_MODEL` in `k8s/base/composer-config.env`; to change it, uncomment the `composer-config` merge in `k8s/local/kustomization.yaml` and set it in `k8s/local/composer.env`. An overlay created before the composer existed needs the `composer-llm` `secretGenerator` entry from `k8s/local/kustomization.yaml.example` added by hand.

   Check what will be deployed with `kubectl kustomize k8s/local`. Before committing, `git status` should show nothing under `k8s/local/` except `*.example` files.
4. Change the Ingress hosts in `k8s/base/ingress.yaml` and `PUBLIC_BASE_URL` in `k8s/base/backend-config.env` (default `sight-reading.donaldforbes.com`, with a Let's Encrypt certificate from the `letsencrypt-http01` Issuer in `k8s/base/issuer.yaml`), then apply:
   ```bash
   make k8s-apply   # kubectl apply -k k8s/local
   ```
   The generated ConfigMap and Secrets have content-hash name suffixes. When you change a setting or rotate a credential and apply again, the backend rolls out with the new values. Each change leaves the previous copies behind in the cluster; delete old `backend-config-*`, `temporal-credentials-*`, `temporal-tls-*` and `sight-reading-auth-*` objects when you like.

The Ingress uses `ingressClassName: traefik` and sends `/api` to the backend and everything else to the UI. The backend is stateless, so both Deployments can be scaled freely.

## Sight reading

**Play: Sight Reading** on the home screen offers the user's last 10 pieces or a new one at their grade (`gradeLevel` in Settings).

- **A new piece.** The API first lists the running `PieceWorkflow`s. Each one's memo holds its grade, creation time and status, so one listing finds the ready pieces at the user's grade without querying each workflow, and without custom search attributes. It gives the user one they haven't seen. If there isn't one, `compose_tune` starts a new piece, which then joins the shared cache for other users. While one of the user's pieces is still composing, asking again returns that piece rather than starting another AI run.
- **While a piece is composed,** the UI polls `/api/pieces/{name}` every 4 seconds and scrolls a line of "working" phrases along the bottom of the screen.
- **Playing.** The piece fills the screen, laid out for a phone held upright, with the screen kept on (Screen Wake Lock). The app asks for a portrait lock where the browser allows one. The player gets 30 seconds to look through it, then the screen flashes, and the music stays up until they tap **Finished**.
- **Engraving.** [Verovio](https://www.verovio.org) (LGPL-3.0) draws the MusicXML as SVG at the screen's width. Its WebAssembly build is about 8 MB, so it is loaded only when a piece is first shown, and the service worker caches it then rather than at install.

## Composer

`composer/` is a separate Temporal worker, on its own task queue (`music-composer`), that writes original piano sight-reading pieces for a grade. The backend starts pieces for users (see [Sight reading](#sight-reading)); the command-line tool can also start and fetch them directly. See [docs/specification.md](docs/specification.md#composer-service) for the full behaviour.

- **One workflow per piece.** `PieceWorkflow` has the ID `piece-<name>`. The name is three lower-case letters or digits that identify the piece. Its input is the grade (1–8, the ABRSM piano grades the app uses), the name and `keep_days` (default 7). It records when it was created, composes the piece, then keeps it for `keep_days` and completes.
- **Query `get_piece`.** It returns the name, grade, creation and expiry times, the status (`composing`, `ready` or `failed`), the title, key, time signature and number of bars, and the MusicXML once the piece is ready. Temporal can still answer the query after the workflow has finished, for as long as the namespace keeps its history.
- **A durable agent.** The piece is written by a [Pydantic AI](https://ai.pydantic.dev/) agent with Pydantic AI's Temporal integration (`TemporalDurability`). The agent loop runs inside the workflow, and each model request runs as its own Temporal activity (streamed, with heartbeats), so a worker restart resumes from the last finished request. The client connects with `PydanticAIPlugin`, which supplies the payload converter and sandbox settings and registers the agent's activities on the worker.
- **Checked output.** The workflow picks a key and time signature allowed at the grade. Each reply is checked (`composer/composer/musicxml.py`): it must be one piano part on two staves, with the right number of bars, the requested key and time signature, and every voice filling every bar. A failing score goes back to the model with the list of problems, up to four times. If a run still has no valid score, the workflow starts a fresh run, up to three runs. Failed model requests are retried up to five times, except errors that retrying can't fix, such as a missing or rejected API key: these fail the piece straight away.
- **Grade limits.** `composer/composer/grades.py` paraphrases the usual progression of ABRSM sight-reading tests. It is not ABRSM's text, so check it against the current syllabus. Pieces are 4 bars at grade 1, up to 6 at grade 2, 6 to 8 at grade 3 and 8 from grade 4.

**Model and API key.** `COMPOSER_MODEL` is a Pydantic AI model id, `<provider>:<model>`. The default is `anthropic:claude-opus-5-5`; `openai:<model>` also works. The provider reads its key from `ANTHROPIC_API_KEY` or `OPENAI_API_KEY`. Locally, set them in `.env` (git-ignored; see `.env.example`). A variable already set in the shell that runs `docker compose` takes precedence over `.env`. On Kubernetes, the key comes from the `composer-llm` Secret (see [Deploy to Kubernetes](#deploy-to-kubernetes)). Never commit a key.

**Try it** with the stack running (`make up`):

```bash
docker compose exec composer python -m composer.cli start --grade 5 --wait > piece.musicxml
docker compose exec composer python -m composer.cli get <name>   # details on stderr, MusicXML on stdout
```

Or from the host, against the local dev server: `cd composer && uv run composer start --grade 3 --wait -o piece.musicxml`.

## REST API

The UI calls these endpoints. The `/api/me` endpoints act on the signed-in user's workflow, taken from the session cookie, and return `401` without one.

| Method & path                                  | Temporal operation                                                                   |
| ---------------------------------------------- | ------------------------------------------------------------------------------------ |
| `GET /api/auth/config`                         | none: whether Google sign-in is on, and the minimum password length                  |
| `POST /api/auth/password` `{userName, password}` | update-with-start `password_challenge`, then `register_password` or `record_password_attempt` |
| `GET /api/auth/google/login`                   | none: redirects to Google                                                            |
| `GET /api/auth/google/callback`                | update-with-start `login` on `sight-reading-google@<hash>`                           |
| `POST /api/auth/logout`                        | none: clears the session                                                             |
| `GET /api/me`                                  | query `get_profile`                                                                  |
| `GET /api/me/settings`                         | query `get_settings`                                                                 |
| `PUT /api/me/settings`                         | update `update_settings`                                                             |
| `POST /api/me/tests`                           | update `start_test` (returns all the notes)                                          |
| `POST /api/me/tests/{testId}/answers`          | update `submit_answer` (checks it, returns result)                                   |
| `POST /api/me/tests/{testId}/abandon`          | update `abandon_test`                                                                |
| `GET /api/me/history`                          | query `get_history`                                                                  |
| `GET /api/me/tunes`                            | query `get_tunes` (the latest 10 sight-reading pieces)                               |
| `POST /api/me/tunes/new`                       | lists ready `PieceWorkflow`s; then update `add_tune`, or update `compose_tune` (starts a child piece) |
| `GET /api/pieces/{name}`                       | query `get_piece` on `piece-<name>` (the composer's workflow)                         |
| `GET /api/healthz`                             | liveness: the worker is running                                                      |

Other status codes:

- `404`: the user's workflow has closed because history retention expired. The session is cleared and the UI returns to the sign-in screen.
- `404` from `/api/pieces/{name}`: the piece has expired. The session is kept.
- `409`: the workflow's validator rejected an update, for example an answer sent out of order.
- Password sign-in can also return:
  - `401`: wrong password
  - `422`: invalid username or password
  - `423`: account locked
  - `429`: rate limited

## How the workflow works

`backend/sight_reading/workflows.py` – `UserWorkflow`:

- **Login.** Update-with-start with `WorkflowIDConflictPolicy.USE_EXISTING`, using the workflow ID `sight-reading-<username>` (matched case-insensitively with whitespace collapsed) or `sight-reading-google@<128-bit HMAC-SHA256 of the email, in lower-case base32>`. A new user gets the default settings. A *returning user* is one who logged in within the last 40 days.
- **Passwords.**
  - The workflow stores only an argon2id hash. The API hashes and checks passwords, so the plain password never reaches Temporal.
  - The workflow counts consecutive failures and locks the account for 10 minutes after 10 of them.
  - See [the specification](docs/specification.md#how-a-password-sign-in-works).
- **Tests.** `start_test` picks the notes with `workflow.random()`, so they are the same on replay. `submit_answer` scores each answer and the UI shows the result for 1 second. The last answer returns the full result: each question, its time, and a tick or cross.
- **Timers.** The main loop waits on one deadline:
  - During a test, the deadline is the question time-out. A test that times out is closed. It is thrown away if one question or fewer was answered; otherwise accuracy and average time are calculated over the answered questions.
  - Between tests, the deadline is the history-retention period. Every update resets it. If it expires, the workflow completes.
- **Sight-reading pieces.** The user's workflow keeps the pieces they have been given (`tunes`, newest first, at most 50), each identified by its piece name and the piece workflow's run ID, since names are reused once a piece expires. `add_tune` records a piece from the shared cache. `compose_tune` starts a new `PieceWorkflow` as a child on the composer's task queue with `ParentClosePolicy.ABANDON`, so the piece keeps running, and stays available to other users, after the user's workflow closes. See [Sight reading](#sight-reading).
- **Continue-as-new.** When Temporal suggests it, individual tests are rolled up into daily totals, and into weekly totals once the history nears 2 MB. Raw counts are kept so averages stay exact. Settings, history and any test in progress carry over to the new run.

## How I've read the gaps in the spec

- **Question time-out** is in seconds: default 500, range 180–1000.
- **Scope** ranges:

  | Scope            | Range                                               |
  | ---------------- | --------------------------------------------------- |
  | Bass + treble    | G2–C4 on the bass clef and C4–F5 on the treble clef |
  | Bass, G to C     | G2–C4                                               |
  | Treble, C to F   | C4–F5                                               |
  | Alto             | F3–G4 on a single alto stave                        |
  | Tenor            | D3–E4 on a single tenor stave                       |
  | Great octave     | C2–B2                                               |
  | Small octave     | C3–B3                                               |
  | One-lined octave | C4–B4                                               |
  | Two-lined octave | C5–B5                                               |
  | All              | C2–B5                                               |

  For octave scopes, notes below middle C go on the bass clef and the rest on the treble clef.
- **Sharps and flats.** An answer must match the spelling shown, so C♯ is not accepted for D♭. Unusual spellings (E♯, B♯, C♭, F♭) are never generated.
- **Starting a new test** while one is running closes the old one as *abandoned*, using the same rule as a time-out. The game screen also has a *Quit test* link.
- **Times** are measured in the browser, from when the stave is drawn to when an answer is clicked, so network delay doesn't count.
- **Daily and weekly roll-ups** use UTC days, and weeks starting on Monday.
