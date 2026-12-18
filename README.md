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
- Temporal Web UI: <http://localhost:8233>. Each user is a workflow called `sight-reading-<username>` (or `sight-reading-google@<hash of the email>` for Google accounts) in the `music-sight-reading` namespace; each piece is a workflow called `piece-<name>` in `music-composer`.

The dev server starts with both namespaces, as in production, and the one-shot `temporal-setup` service then creates the composer's Nexus endpoint (see [Namespaces and Nexus](#namespaces-and-nexus)).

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

The composer connects to its own namespace. Give it a profile too (`COMPOSER_TEMPORAL_PROFILE`, default `composer`), or set `COMPOSER_TEMPORAL_ADDRESS`, `COMPOSER_TEMPORAL_NAMESPACE` and `COMPOSER_TEMPORAL_API_KEY` in `.env` (see `.env.example`).

Then start the stack without the dev server, pointing at that file and profile (or set them in a `.env` file; copy `.env.example`):

```bash
TEMPORAL_CONFIG=~/.config/temporalio/temporal.toml TEMPORAL_PROFILE=cloud docker compose up -d --build --wait
```

For mTLS, use `[profile.<name>.tls]` with `client_cert_data` / `client_key_data`. The file is mounted into the container, so cert file paths would have to exist there.

`docker compose down` keeps the data; `docker compose down -v` wipes it.

### Namespaces and Nexus

The app uses two namespaces and one Nexus endpoint, the same locally and in production:

| Name | What it is |
| --- | --- |
| `music-sight-reading` namespace | The backend: one `UserWorkflow` per user. |
| `music-composer` namespace | The composer: one `PieceWorkflow` per piece. |
| `music-composer` Nexus endpoint | Routes to the `music-composer` task queue in `music-composer`. On Temporal Cloud only `music-sight-reading` may call it. |

`scripts/setup-temporal.sh` creates whichever of these is missing and leaves the rest alone:

```bash
make temporal-setup                                   # a dev server or self-hosted cluster (temporal CLI), TEMPORAL_ADDRESS=localhost:7233
make temporal-setup-cloud                             # Temporal Cloud, with the Temporal CLI's cloud extension
```

For Temporal Cloud, install the CLI's cloud extension and sign in first: `brew install temporalio/brew/temporal-cloud`, then `temporal cloud login`. The namespaces and the endpoint are created in the Temporal Cloud project named by `TEMPORAL_PROJECT`. The default is `default`, the account's default project. `make temporal-setup-cloud` reads the project, the region for new namespaces (`TEMPORAL_REGION`, with the cloud provider in front, e.g. `aws-ca-central-1`) and the account (the suffix of `TEMPORAL_NAMESPACE`) from the git-ignored `k8s/local/temporal.env`; set them there, or pass `TEMPORAL_PROJECT=`, `TEMPORAL_REGION=` and `TEMPORAL_ACCOUNT=` to make. A namespace that already exists is left in its project; move one with `temporal cloud namespace move-to-project`. The cloud extension also reads an API key from `TEMPORAL_API_KEY`, so unset that if it holds a namespace-only key.

The endpoint's description, shown in the Temporal UI and on Temporal Cloud, is the full API of the composer's Nexus service: its operations, inputs, outputs and errors. It comes from `composer/nexus-endpoint.md`, and running the script again refreshes it.

On Temporal Cloud the namespaces are `music-sight-reading.<account>` and `music-composer.<account>`. The backend's key only needs `music-sight-reading.<account>`, because the backend reaches the composer through Nexus. The composer connects to `music-composer.<account>` with a key of its own.

Each app has its own credentials, so neither can reach the other's namespace: the backend reaches the composer only through Nexus. After creating the namespaces and the endpoint, `make temporal-setup-cloud`:
- **Checks the backend's key** (`TEMPORAL_API_KEY_NAME`, e.g. `music-sight-reading-api-key`) can write to `music-sight-reading.<account>`, and warns if not. It never changes it.
- **Makes sure the composer has a service account of its own** (`COMPOSER_SERVICE_ACCOUNT_NAME`, default `music-composer-service-account`) with write access to `music-composer.<account>` and nothing else: created with no account role if it's missing, given write if it has less, and never lowered.
- **Looks for that account's API key** (`COMPOSER_API_KEY_NAME`, default `music-composer-api-key`). The CLI can only create keys for the person signed in, so when it's missing the script says how to create it in the Cloud UI. Then it asks you to paste the key (hidden as you type) and saves it in `k8s/local/composer-temporal-secret.env`, readable only by you. That file feeds the `composer-temporal-credentials` Secret, which the composer uses in place of the shared `temporal-credentials` key. `make k8s-init` creates the file empty, and an empty one changes nothing. Once it holds a key you aren't asked again; to replace it, delete its `TEMPORAL_API_KEY` line and run the setup again. Then deploy with `make k8s-apply`.

Listings are read page by page, since an account can hold far more API keys and service accounts than fit on one page.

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
cd backend && uv run pytest     # note picking, summaries, workflow tests, and pieces through Nexus against a fake composer (local dev server)
cd composer && uv run pytest    # MusicXML checks, the agent, the durable piece workflow and the Nexus service (scripted model)
scripts/test-setup-temporal.sh  # the Temporal Cloud setup steps, against a fake `temporal` command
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

   **Composer.** The composer runs in its own namespace, so it has its own Temporal settings:
   - `k8s/local/composer.env` (template `composer.env.example`) sets its `TEMPORAL_ADDRESS` and `TEMPORAL_NAMESPACE`, for example `music-composer.<account>.tmprl.cloud:7233` and `music-composer.<account>`, and optionally `COMPOSER_MODEL`. These are merged into the `composer-config` ConfigMap.
   - It uses the API key in `temporal-secret.env` too. If that key can't use the composer's namespace, put another in `composer-temporal-secret.env` and uncomment the `composer-temporal-credentials` generator.
   - Put the AI provider's key in `k8s/local/llm-secret.env` (`ANTHROPIC_API_KEY` or `OPENAI_API_KEY`). It becomes the `composer-llm` Secret.
   - The backend calls the composer through the Nexus endpoint named by `COMPOSER_NEXUS_ENDPOINT` in `backend-config.env` (default `music-composer`). Create the namespace and endpoint first, with `make temporal-setup-cloud` or `make temporal-setup` (see [Namespaces and Nexus](#namespaces-and-nexus)).
   - An overlay created before these changes needs the `composer-config` merge and the `composer-llm` generator from `k8s/local/kustomization.yaml.example` added by hand, and a `k8s/local/composer.env`.

   Check what will be deployed with `kubectl kustomize k8s/local`. Before committing, `git status` should show nothing under `k8s/local/` except `*.example` files.
4. Change the Ingress hosts in `k8s/base/ingress.yaml` and `PUBLIC_BASE_URL` in `k8s/base/backend-config.env` (default `sight-reading.donaldforbes.com`, with a Let's Encrypt certificate from the `letsencrypt-http01` Issuer in `k8s/base/issuer.yaml`), then apply:
   ```bash
   make k8s-apply   # kubectl apply -k k8s/local
   ```
   The generated ConfigMap and Secrets have content-hash name suffixes. When you change a setting or rotate a credential and apply again, the backend rolls out with the new values. Each change leaves the previous copies behind in the cluster; delete old `backend-config-*`, `composer-config-*`, `temporal-credentials-*`, `temporal-tls-*` and `sight-reading-auth-*` objects when you like.

The Ingress uses `ingressClassName: traefik` and sends `/api` to the backend and everything else to the UI. The backend is stateless, so both Deployments can be scaled freely.

## Home screen summary

Once any game has results, the home screen shows **History** with *Note · Key · Sight Reading* beside its title (the selected one in bold): Name the Note and Name the Key show tests taken, average accuracy and average time; Sight Reading shows submissions, average score and best score. **Streaks** count the local days with practice in any game: a recorded Name the Note or Name the Key test, or a submitted sight-reading score (listening without submitting doesn't count). The user's workflow keeps the streak over every game (`streak`; state from before it existed starts from Name the Note's), and `GET /api/me/summary` returns each game's totals and the streak.

## Name the Key

**Name the key** on the home screen shows a grand staff (treble and bass joined by a brace) with a key signature on both staves, and the player taps the signature among the buttons below.

- **The questions** come from the keys of the player's grade and every grade below it (`gradeLevel` in Settings), the same table Name the Note uses for its key signatures (`backend/sight_reading/keys.py`), whatever the sharps and flats settings. Every signature comes up before any repeats, the same one never comes twice in a row, and each question shows one of that signature's keys.
- **The buttons** are cumulative: one for each key signature at the grade or below, in the order no signature, then sharps, then flats. Each button names only the keys the signature is at that grade, the major over its relative minor (`G major` / `E minor`), not the number of sharps or flats. A major key and its relative minor share a signature, and the stave alone can't tell them apart, so either names the right answer.
- **Like Name the Note:** the number of questions and the question time-out come from Settings, each answer is timed from when the staves are drawn, the right answer shows for a moment, and the results list each key shown, the answer and its time. A test cut short with one answer or fewer isn't recorded.
- **History** keeps its own record (`key_history`, rolled up into days and weeks on continue-as-new like Name the Note's), so its accuracy and speed are charted on their own. A selector at the top of **Results** shows one game at a time: Name the Note, Name the Key or Sight reading.

## Sight reading

**Sight Reading** on the home screen offers the pieces the user has played in the last 7 days, or a new one at their grade (`gradeLevel` in Settings). Older pieces stay in the user's workflow, so they are never given again, but aren't listed.

- **Through Nexus only.** The backend never connects to the composer's namespace: it calls the composer's Nexus service (`ComposerService`, behind the `music-composer` endpoint). The user's workflow picks pieces and keeps the user's index of them. The API fetches the pieces themselves with [standalone Nexus operations](https://docs.temporal.io/develop/python/nexus/standalone-operations) (Public Preview), so no score ever passes through the user's workflow or its history.
- **A new piece** is picked by the user's workflow (`request_piece` update), which returns only its index entry:
  1. If the user's latest piece is still being composed, it checks with `get_piece`, asking for the metadata only (`include_musicxml=False`). If the piece is still composing or now ready, that piece is returned again, so repeated taps don't start extra AI runs. If it failed or expired, the workflow carries on below.
  2. Otherwise `find_piece` looks for a ready piece at the user's grade that they haven't seen. Each `PieceWorkflow` is started with its grade in the `grade` search attribute (an `Int`, added to the composer's namespace by `scripts/setup-temporal.sh`), so the composer lists only running pieces of that grade, and keeps its creation time and status in its memo.
  3. Otherwise `start_piece` starts a new one, which then joins the shared cache for other users.
- **Opening a piece.** The API first checks with the `get_tunes` query that the piece is in the user's index (409 if not). It then calls `get_piece` as a standalone Nexus operation, which returns the MusicXML once the piece is ready, and sends that straight to the UI. The user's workflow keeps only an index entry for each piece (name, run ID, grade, title, time signature, bars, dates and status), never the MusicXML.
- **Playing a piece keeps it.** When the piece is ready, the API calls `keep_piece` (also standalone), which signals the `PieceWorkflow` (`keep`) to stay for another 7 days from now. It then sends the user's workflow the `piece_opened` signal, which refreshes the index entry and moves the piece to the top of the user's list. So a piece played 5 days ago can be played again, and is then listed and available for 7 more days. A failed `keep_piece` doesn't stop the piece being shown.
- **While a piece is composed,** the UI asks for it every 5 seconds and scrolls a line of "working" phrases along the bottom of the screen. Each check is a `get_tunes` query plus a standalone `get_piece`. `piece_opened` is sent only when the piece is ready or its status has changed, so polling writes nothing to the user's workflow history. The index can show a stale status for a piece the user hasn't opened since. That is only visible in the list, and opening the piece corrects it.
- **Playing.** The piece fills the screen in landscape, with the screen kept on (Screen Wake Lock). The app goes full screen and locks the orientation to landscape where the browser allows it: Android, when the piece opens straight after a tap, since browsers only grant full screen then. Elsewhere, including on iPhones, which can't lock orientation, a phone held upright shows a hint to turn it sideways. The whole score is fitted below the title bar without scrolling. The player gets 30 seconds to look through it, then the screen flashes, and the music stays up until they tap **Finished**.
- **Hearing it.** **▶ Play**, left of **Finished**, plays the piece on a piano; tap again (**■ Stop**) to stop. Verovio turns the MusicXML into MIDI at the tempo the score marks, [@tonejs/midi](https://github.com/Tonejs/Midi) (MIT) reads the notes back out, and a small Web Audio sampler (`ui/src/audio/piano.ts`) plays them with the [Salamander Grand Piano](https://archive.org/details/SalamanderGrandPianoV3) (Alexander Holm, CC BY 3.0; see `ui/public/piano/LICENSE.txt`). It has one sample every six semitones from C2 to C7 (about 700 KB), and other notes are pitch-shifted from the nearest. Nothing is downloaded until the first tap, and the service worker then caches the samples. It works on laptops, Android and iPhone. On an iPhone, Safari 17 and later plays it even with the silent switch on; older versions follow the switch.
- **Scoring your playing.** When the 30 seconds are up, the centre of the bar becomes **Start Listening**. Tap it and play: it reads **Listening**, with a pulsing dot. It stops by itself once the end of the piece has been played and the room goes quiet (or after 3 times the piece's length plus 15 s, and at least 60 s). Tapping **Listening** stops early, and the take is scored as far as it got. The score shows under the bar, with the notes and timing behind it and **Submit**, which keeps it (`record_sight_reading`) for the chart in History. Starting to listen again drops the last take. **▶ Play** stops and drops any take, so the app never scores its own playing. Everything happens in the browser (`ui/src/listen/`): no audio is recorded or sent, only the scores. How it scores:
  - Every 50 ms the microphone's sound is folded into *chroma*: how strongly each of the 12 pitch classes is sounding, whatever the octave. Unlike single-note pitch detection this follows chords and two hands, and needs no model. The score's chroma comes from the same Verovio MIDI that **Play** uses.
  - Dynamic time warping aligns the two, so hesitations and tempo changes are allowed. **Notes** is the share of the score's notes heard at the right pitch class as they start, lowered a little for wrong or extra notes sounding alongside. Notes not reached count as missed. **Timing** is how steady the heard notes were against the player's own pulse (within half a beat earns some credit), and how near the tempo was to the marked one (within about ±19% is free). Only beats whose notes were heard earn timing credit.
  - The raw quality (70% notes, 30% timing) is raised to a power set by **Scoring** in Settings (Very lenient, Lenient, Standard (the default, which shows the raw quality), Strict, Expert). The powers are chosen so that a take scoring 90% on Very lenient scores 60% on Expert.
  - Limits: chroma ignores octaves, so a wrong note whose pitch class is sounding anyway (often in the other hand) isn't caught. Scores depend on the room and the microphone. The thresholds were tuned on synthesised piano sound, not yet on real recordings. The microphone needs HTTPS (or localhost), so a phone reaching a laptop's dev server over plain HTTP can't listen.
- **Engraving.** [Verovio](https://www.verovio.org) (LGPL-3.0) draws the MusicXML as SVG at the screen's width. It is sized for reading rather than scaled to fit (`ui/src/score/engrave.ts`). The staff is about 7 mm tall on screen; it grows to 9 mm on a larger screen when that needs no more lines and still fits, and shrinks to 6.5 or 6 mm on a small one when that makes it fit, else the score scrolls. Each bar's natural width is measured, and the piece goes on as few lines as fit at that size: at most 4 bars a line, shared evenly, spaced no tighter than 80% of natural. Every line is stretched to the full width, with side margins under 1 cm, and the score is laid out again when the screen size or orientation changes. Its WebAssembly build is about 8 MB, so it is loaded only when a piece is first shown, and the service worker caches it then rather than at install.

## Composer

`composer/` is a separate Temporal worker, in its own namespace and on its own task queue (both `music-composer`), that writes original piano sight-reading pieces for a grade. It serves them through a Nexus service, `ComposerService`, with four synchronous operations:
- `find_piece`: a ready piece at a grade, other than the ones listed;
- `start_piece`: starts a new piece and returns its name and run ID at once;
- `get_piece`: a piece's details, with its MusicXML when asked;
- `keep_piece`: keeps a piece for another `keep_days` from now, by signalling its workflow.

`start_piece` starts the `PieceWorkflow` on its own, not as a workflow-run operation, so the piece lives its full `keep_days` whatever happens to the caller. It is idempotent: a repeated Nexus request finds the piece it started the first time. The backend keeps its own copy of the contract in `backend/sight_reading/composer_service.py`. See [Sight reading](#sight-reading) for how the backend uses it. The command-line tool can also start and fetch pieces directly, in the composer's namespace. See [docs/specification.md](docs/specification.md#composer-service) for the full behaviour.

- **One workflow per piece.** `PieceWorkflow` has the ID `piece-<name>`. The name is three lower-case letters or digits that identify the piece. Its input is the grade (1–8, the ABRSM piano grades the app uses), the name and `keep_days` (default 7). It records when it was created, composes the piece, then keeps it for `keep_days` and completes. The `keep` signal moves the expiry to `keep_days` from then (never earlier), so pieces people keep playing stay.
- **Query `get_piece`.** It returns the name, grade, creation and expiry times, the status (`composing`, `ready` or `failed`), the title, key, time signature and number of bars, and the MusicXML once the piece is ready. Temporal can still answer the query after the workflow has finished, for as long as the namespace keeps its history.
- **A durable agent.** The piece is written by a [Pydantic AI](https://ai.pydantic.dev/) agent with Pydantic AI's Temporal integration (`TemporalDurability`). The agent loop runs inside the workflow, and each model request runs as its own Temporal activity (streamed, with heartbeats), so a worker restart resumes from the last finished request. The client connects with `PydanticAIPlugin`, which supplies the payload converter and sandbox settings and registers the agent's activities on the worker.
- **Checked output.** The workflow picks a key and time signature allowed at the grade, and a random theme (`composer/composer/themes.py`) for the title and character of the music. Whoever starts the piece passes in the 30 most recent titles, which the agent must not reuse. Each reply is checked (`composer/composer/musicxml.py`): it must be one piano part on two staves, with the right number of bars, the requested key and time signature, and every voice filling every bar. A failing score goes back to the model with the list of problems, up to four times. If a run still has no valid score, the workflow starts a fresh run, up to three runs. Failed model requests are retried up to five times, except errors that retrying can't fix, such as a missing or rejected API key: these fail the piece straight away.
- **Grade limits.** `composer/composer/grades.py` paraphrases the usual progression of ABRSM sight-reading tests. It is not ABRSM's text, so check it against the current syllabus. Pieces are 4 bars at grade 1, up to 6 at grade 2, 6 to 8 at grade 3 and 8 from grade 4.

**Model and API key.** `COMPOSER_MODEL` is a Pydantic AI model id, `<provider>:<model>`. The default is `anthropic:claude-opus-5-5`; `openai:<model>` also works. The provider reads its key from `ANTHROPIC_API_KEY` or `OPENAI_API_KEY`. Locally, set them in `.env` (git-ignored; see `.env.example`). A variable already set in the shell that runs `docker compose` takes precedence over `.env`, but the `make` targets drop a shell `ANTHROPIC_API_KEY` or `OPENAI_API_KEY` that `.env` also sets, so the `.env` key wins. On Kubernetes, the key comes from the `composer-llm` Secret (see [Deploy to Kubernetes](#deploy-to-kubernetes)). Never commit a key.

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
| `POST /api/me/key-tests`                       | update `start_key_test` (Name the Key: the questions and the answer buttons)          |
| `POST /api/me/key-tests/{testId}/answers` `{questionIndex, fifths, elapsedMs}` | update `submit_key_answer`                          |
| `POST /api/me/key-tests/{testId}/abandon`      | update `abandon_key_test`                                                            |
| `GET /api/me/history`                          | query `get_history` (Name the Note tests, Name the Key tests as `keyPoints`, and submitted sight-reading scores) |
| `GET /api/me/tunes`                            | query `get_tunes` (the sight-reading pieces played in the last 7 days)               |
| `POST /api/me/tunes/new`                       | update `request_piece`, which calls the composer's Nexus operations `get_piece` (metadata only, if a piece is composing), `find_piece` or `start_piece`; then, for a ready piece, as for `open` |
| `POST /api/me/tunes/open` `{name, runId}`      | query `get_tunes` (is it the user's?), standalone Nexus `get_piece` (returns the MusicXML once ready), then, once ready, standalone `keep_piece` and signal `piece_opened` |
| `POST /api/me/tunes/score` `{name, runId, score, noteAccuracy, timingAccuracy, strictness}` | update `record_sight_reading` (keeps a scored performance of one of the user's pieces; 409 if it isn't theirs) |
| `GET /api/healthz`                             | liveness: the worker is running                                                      |

Other status codes:

- `404`: the user's workflow has closed because history retention expired. The session is cleared and the UI returns to the sign-in screen.
- A piece that has expired comes back with status `expired`; opening a piece the user was never given is a `409`.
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
  - During a test (Name the Note or Name the Key), the deadline is the question time-out. A test that times out is closed. It is thrown away if one question or fewer was answered; otherwise accuracy and average time are calculated over the answered questions.
  - Between tests, the deadline is the history-retention period. Every update resets it. If it expires, the workflow completes.
- **Sight-reading pieces.** The user's workflow keeps an index of the pieces they have been given (`tunes`, most recently shown first, at most 50), each identified by its piece name and the piece workflow's run ID, since names are reused once a piece expires. The pieces themselves live in the `music-composer` namespace. The `request_piece` update picks new ones through Nexus and the `piece_opened` signal keeps the entries current. The MusicXML never passes through the workflow: the API fetches it with standalone Nexus operations. See [Sight reading](#sight-reading).
- **Sight-reading scores.** Each submitted score (`sight_reading`: when, which piece, its grade and title, the score, notes, timing and strictness) is kept for the History chart, the newest 500, and carried over on continue-as-new.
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
