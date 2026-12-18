# Specification of application

# Overview

This is an app specifically designed for a student of music.  It will allow the user to start a test, the test will show a number of pictures of the music stave.  The stave will show the base and treble clefs with a single crotchet note in it.  The user must select the note it represents and will be timed in doing so.    The user will be shown a number of differnt notes and once all notes identified the results will be shown, which they answered correctly and the time it took for each.

The results of each run are captured and then graphs can be created over time that show the accuracy (how many correc for each test) and performance (average time to answer the question). 

# Technical implementation instructions
The UI is to be made appropriate to show either on a mobile phone or a computer browser.  It is to be written using typescript and react.
The backend is to be a Temporal application and the data for each test will be captured in a workflow.  The backend worker application is to be written in python.
All Temporal related work is done via the worker.  It will provide a REST endpoint that the UI can call to start workflows, query existing, send signals etc.

# user experience
The first screen is the sign-in screen. The user signs in either with a username and password or with their Google account; the details are in [Login](#login) below. The system automatically checks whether the user has used the system in the last 40 days, to welcome them back.  
Once logged in they see a title of the "user name - Sight Reading". At the far right hand of the top of the screen there is a settings icon that if the user clicks will bring up the abilty to set some settings.  The details of what can be changed and what the defaults are is descrived later.
This screen will have a single button to play the game.  In the future there may be more "game" options but initial release will just have one.
A second button will be available for an existing user the button will be called "Results". If clicked the user can see their performance over time.
Once a user has results in any game, this screen also shows a summary. Its **History** box has the games beside its title, *Note · Key · Sight Reading*, the selected one in bold (it starts on the first game with results), and shows that game's totals: for Name the Note and Name the Key, the number of tests taken, the average accuracy and the average time per answer; for Sight Reading, the number of submitted scores, the average score and the best score. Below it are the current streak and the best streak, over every game. The current streak counts consecutive days (in the user's local time) with at least one of: a recorded Name the Note test, a recorded Name the Key test, or a submitted sight-reading score (listening to a piece without submitting its score doesn't count). It goes back to 0 once a whole day is missed and restarts at 1 with the next practice. The best streak is the longest current streak so far and is never reset. Streaks from before Name the Key and Sight Reading counted carry on from the Name the Note streak.

## Game Screen
This screen is displayed if the user wants to play the game.  The settings will define how many questions will be in the quiz and how widely the notes may vary.  
The screen will show a graphic with both Base and Treble Clefs in for all scopes, except the Alto and Tenor scopes, which show a single stave with the Alto or Tenor Clef.  There will be one crotchet displayed on screen.  
Below the screen will be buttons with letters A, B, C, D, E, F, G
Just below these will be the same series of letters followed by a superscript sharp symbol if teh settings includes sharps
Just below these will be the same series of letters followed by a superscript flat symbol if the settings include flats
If the test's key signature contains only sharps the flat row is hidden, and if it contains only flats the sharp row is hidden, since the key's notes cannot be spelled with the other accidental.
When Accidentals are switched on both the sharp and flat rows are always shown, since a sign beside the note can raise or lower any note.

As soon as the display shows the stave a timer is started that times how long it took the user to enter the result.  Once a note has been selected the system will show if the answer was correct and wait for 1.25 seconds before showing the next question/stave.

This repeates until the number of questions has been shown.  Then the quiz is complete and we show all the questions with the correct answer beside it a note of how long it took to be answered and a tick or cross to indicate that the user got it write or wrong.

There is are buttons available to allow the user to return to start or to review historical results.  

## Answering by playing the note
As well as pressing a button, the user can answer by playing the note on an instrument, mainly a piano, into the device's microphone.

- Below the stave is an **Answer by playing** toggle (shown only where the browser can use a microphone: over HTTPS or on localhost). Turning it on asks for microphone permission the first time. Whether it is on is remembered on the device, like Mode, and switched off again if the microphone is refused or missing.
- While listening, a level meter and a *"Heard: C♯4"* readout show what the microphone picks up. The buttons keep working.
- The first clear, steady note played after the stave is drawn is submitted as the answer, timed like a button press. Only a newly struck note counts: a note still ringing from the previous question is ignored, and striking the same key again counts as a new note.
- Played notes are marked by pitch, so any name for the right key counts (playing F♯ for a G♭ is correct), and a correct answer is recorded with the written spelling. With **Octave must match** on (the default) the note must also be played in the octave written on the stave; with it off, any octave counts.
- When a played note is wrong the feedback names both notes with their octaves, e.g. *"✗ You played C5 – it was C4"*, and the results table shows the played note with its octave.
- iOS only lets sound start from a tap, so if listening was left on, the screen may show **Tap to start listening**.
- Pitch detection runs entirely in the browser (the McLeod pitch method, via the `pitchy` library, on about 85 ms of audio at a time). No audio is recorded or sent anywhere: only the detected note's MIDI number travels with the answer. Notes are rounded to the nearest semitone, so a piano up to half a semitone out of tune still works.
- Transposing instruments (B♭ clarinet, trumpet) are not supported, as the pitch they sound is not the note written.

## Table of scales used for each grade.
Grade 1 also covers the Initial level below it (C major and D minor, in 4/4 and 2/4). The same table sets the keys of the note game's key signatures and of sight-reading pieces. Tests and pieces started before this table replay with the scales they started with (the `grade-keys-2026-12` and `grade-table-2026-12` patches).

| Level | New major scales | New minor scales | Key signatures | New time signatures (pieces) |
|---|---|---|---|---|
| 1 (with Initial) | C, G, F | D, A | none; 1♯; 1♭ | 4/4, 2/4, 3/4 |
| 2 | D | E, G | 2♯; 1♯; 2♭ | none |
| 3 | A, B♭, E♭ | B | 3♯; 2♭; 3♭; 2♯ | 3/8 |
| 4 | none | none | — | 6/8 |
| 5 | E, A♭ | F♯, C | 4♯; 4♭; 3♯; 3♭ | none |
| 6 | none | C♯, F | 4♯; 4♭ | 9/8, 5/8, 5/4 |
| 7 | none | none | — | 7/8, 7/4 |
| 8 | B, D♭ | none | 5♯; 5♭ | 12/8 |

When running a test where the user will be shown some sharps please use the key signature of one of the scales that include sharps to define the notes that are sharpened.  The key signature can be selected at random but should remain consistent throught the test.  The key signature can be selected from the selected grade level of the user and can  use any scale from that grade or the lower ones.  eg. If the user is grade 3 then use the scales from grade 1, 2 & 3 to select the key signature.

The same process for flats but obviously use the scales that include flat notes rather than sharps.

If the user has selected both flats and sharps then show either key signature.

This means there is no need to display a sharp or flat on the notes themselves as they are shown up.

## Accidentals
Accidentals can be switched on with or without a key signature. When they are, some notes are shown with a sharp, flat or natural sign beside them, chosen at random, and the rest are shown plain. A sign beside a note overrides the key signature for that note: in G major an F with a natural sign is F natural, while a plain F is F sharp. A sign that only repeats the key is never shown: no sharp on F in G major, and no natural sign on a note the key already leaves natural (e.g. C in G major, or any note without a key signature). A natural sign therefore only appears on a note the key makes sharp or flat. As with key signatures, E♯, B♯, C♭ and F♭ are never asked.




## Settings
|Setting description | Setting Default | Setting Min value or options | Setting max value|
|--------------------|-----------------|-------------------|------------------|
|Number of Questions | 10              | 3                 | 20               |
|Scope               |Bass+treble.     | Bass - GtoC, Treble- C to F, Alto, Tenor, GreatOctave, Small Octave, One-lined Octave, Two Lined Octave, all - 4 octaves|
| Key signature      | off | When on, choose Sharps, Flats or both (both are ticked when it is switched on). It is on whenever either is chosen. |
| Accidentals        | off | Random ♯, ♭ and ♮ signs beside some notes; can be combined with a key signature. |
| Questions time out | 300 | 180 | 1000|
| History Retention | 30 (guests: 2 days, i.e. 48 hours, and cannot be changed) | 1 | 90 |
| Grade level | 5 | 1 (Grade 1 to Grade 8) | 8 |
| Octave must match | on | When on, a note played on an instrument must be in the written octave; when off, any octave counts. Button answers are unaffected. |
| Mode | System default | System default, Light, Dark |

The Mode setting controls whether the app is displayed with a light or dark colour scheme; "System default" follows the operating system's preference. It is a per-device display preference, so it is stored in the browser rather than in the user's workflow.




# Backend processing
The backend of this application is based on Temporal workflows.  When a user initially "logs on" the app will send an update with start to start the workflow, using their username (or, for Google accounts, their email address) as the unique workflow id; see [Login](#login).  If the workflow already exists then this will return the settings they have selected.  If it is a new workflow then the settings are set using the defaults and these are returned.
When the user selectes to play the game the workflow will return a series of notes to select, the number being determined by the number of questions.  As the user answers questions the app will send a message to provide the success or fail result and the time it took from the display of the image with the notes to the time the user selected the note to show.  Once the final question is responded to the workflow will calculate the accuracy of the user in this test and the average time it took to complete the questions.  If the user does not respond to a question in 5 minutes (Configurable) then the workflow will automatically set that test as complete, calculate the accuracy and average time for the questions that were answered.  If only 1 question was answered then throw away the results for this test.

At any point the user can request to see the historical results, when this query comes in return the summarised data showing the test date/time, accuracy and average time for all the tests that are on record.

If the user does not interact with the workflow for the duration of he history retention then the workflow can be closed.  Every time the user interacts with the workflow for the running of a test this timer is reset to continue.  This means a users workflow can last for many months/years and so the continue as new feature will have to be available.  When the workflow is suggested to continue-as-new then summarise the tests, initially on a daily basis and if the data/result set is approaching 2Mb then summarise it to weekly averages.  Ensure the settings are copied into the new workflow on continue-as-new.


# Login

Users can sign in in three ways: with a **username and password**, with their **Google account**, or by choosing **Play as Guest**. All lead to the same app. Each account is one Temporal workflow, and the kinds of account are kept apart:

| Account type | Workflow id | Example |
|---|---|---|
| Username and password | `sight-reading-<username>` (lower case, spaces become `-`) | `sight-reading-clara-schumann` |
| Google | `sight-reading-google@<first 128 bits of the HMAC-SHA256 of the lower-case email, in lower-case base32>` | `sight-reading-google@h4fqx2…k7ma` |
| Guest | `sight-reading-guest-<device id: 128 random bits in lower-case hex>` | `sight-reading-guest-3f9c…a07e` |

The Google id is a hash keyed with `GOOGLE_ID_SECRET`, so email addresses never appear in Temporal and cannot be confirmed by hashing a guessed address. Usernames may not contain `@`, so a username can never produce the same id as a Google account. Usernames that would produce an id starting `sight-reading-guest-` (such as "guest-abc" or "Guest abc") are refused, so a username can never take over a guest account.

## User experience

### Sign-in screen
The screen shows the app title and:

- a **Username** field (1 to 50 characters, no `@`; case and repeated spaces are ignored, so "Clara  Schumann" and "clara schumann" are the same user),
- a **Password** field (at least 5 characters, at most 128),
- the hint: *"New here? Choose a username and a password of at least 5 characters to create your account. Coming back? Use the same username and password as before."*,
- a **Sign in** button, enabled only once both fields are valid,
- below a divider reading "or", a **Sign in with Google** button. It is only shown when Google sign-in is configured on the server,
- below another "or", a **Play as Guest** button, with the hint *"No account needed. Your progress stays on this device and is forgotten after 48 hours without practice."*

There is no separate registration step:

- **New username:** the account is created with that password and the user is signed in.
- **Existing username, correct password:** the user is signed in, on any browser or device.
- **Existing username, wrong password:** the message *"Incorrect password for that username. If you are new, choose a different username."* is shown and the password field is cleared. From the 5th wrong password in a row, the message adds how many attempts are left, e.g. *"3 more incorrect attempts will lock the account for 10 minutes."*
- **10 wrong passwords in a row:** the account is locked for 10 minutes. Any attempt in that time, even with the right password, shows *"Too many incorrect passwords: this account is locked. Try again in N minutes"*. When the lock ends the count starts again from zero. A successful sign-in also resets the count.
- **Too many attempts from one network:** *"Too many sign-in attempts. Try again in N seconds"* (see [Rate limiting](#rate-limiting)).

Users who used the app before passwords existed keep their history: the first password entered for their old name becomes that account's password.

There is no password reset: a password account has no email address to send one to. A user who forgets their password must choose a new username (the old account closes on its own once its history retention period passes).

### Signing in with Google
**Sign in with Google** takes the user to Google's sign-in page. After they choose an account they come back to the app, signed in, with their Google name shown in the title. The first Google sign-in creates the account.

If they cancel, or the account cannot be used, they return to the sign-in screen with a message at the top:

- *"Google sign-in was cancelled or failed. Please try again."*
- *"Your Google account has no verified email address."*
- *"<email> is not allowed to use this app."*: the server can be limited to a list of email addresses.

### Playing as a guest
**Play as Guest** signs the user in without a username, password or Google account. The title shows "Guest".

- The first time, the browser creates a random device id (128 bits, kept in local storage) and the account `sight-reading-guest-<device id>` is created. Later guest sign-ins from the same browser return to the same account, so a guest who practises at least every other day builds up history and streaks.
- A guest's history retention is fixed at 48 hours (2 days). The setting is shown but disabled, and the workflow ignores any other value sent to it. If a guest does not practise for 48 hours their workflow closes and their history is forgotten; the next guest sign-in starts a new, empty account.
- The device id is the guest's only credential: clearing site data, or using another browser or device, gives a different guest account.
- Guest sign-ins share the per-IP rate limit with password sign-ins, as each new device id creates a workflow.

### Remembering the username
A successful username-and-password sign-in sets a `sight_reading_username` cookie holding the username. It lasts 30 days and every password sign-in restarts the 30 days. Signing out keeps it. When the sign-in screen opens it fills the **Username** field from this cookie and puts the cursor in **Password**. Google and guest sign-ins do not set it. The cookie is readable by the page (not `HttpOnly`) and is not a credential.

### Staying signed in and signing out
- Signing in sets a session cookie, so refreshing the page or opening a new tab keeps the user signed in, for up to 24 hours from signing in (configurable). The server enforces this from the signed issue time inside the cookie, so editing the cookie cannot extend it.
- **Sign out** on the home screen ends the session and returns to the sign-in screen.
- If the session has expired, the next action returns the user to the sign-in screen with *"Your session has expired, please sign in again."*
- If the account's workflow has closed because it was inactive for the whole history retention period, the user sees *"Your account was closed after a period of inactivity; sign in again"*. Signing in again starts a new, empty account; for a password account, whatever password is used becomes the new password.

## How a password sign-in works

The password is never stored or sent to Temporal. The API turns it into a salted one-way hash (argon2id), and only that hash is kept, in the user's workflow state. Checking a password means hashing it again with the stored salt and comparing.

1. The UI sends the username and password to `POST /api/auth/password` over HTTPS.
2. The API applies the rate limit for the client's IP address.
3. The API sends a `password_challenge` update-with-start to the user's workflow. It starts the workflow if the username is new and returns the stored hash, if any, and whether the account is locked.
4. If the account is locked, the API refuses the sign-in.
5. **No hash yet (new account):** the API hashes the password and sends `register_password` with the hash. The workflow rejects it if another sign-in claimed the username in the meantime.
6. **Hash exists:** the API checks the password against the hash and reports the result with the `record_password_attempt` update.
   - On success the workflow resets the failure count and records the login.
   - On failure it adds one to the count. At 10 it locks the account until 10 minutes from now and resets the count.
   - Because the workflow keeps the count and the lock, they apply across all backend replicas and are carried over on continue-as-new. Failed attempts do not count as activity, so they do not extend the history retention period.
7. On success the API sets the session cookie and returns the user's settings, as the old login did.

## How a Google sign-in works

1. `GET /api/auth/google/login` redirects the browser to Google (OpenID Connect, scopes `openid email profile`).
2. Google redirects back to `GET /api/auth/google/callback`. The API checks the response, requires a verified email and, if configured, that the email is on the allow list.
3. The API sends the `login` update-with-start to `sight-reading-google@<hash>`, sets the session cookie, and redirects to the app. If the Google account has no display name, the part of the email before the `@` is used.

## How a guest sign-in works

1. The UI sends its device id to `POST /api/auth/guest`. The API refuses anything but 32 lower-case hex characters.
2. The API applies the rate limit for the client's IP address.
3. The API sends the `login` update-with-start to `sight-reading-guest-<device id>`, starting the workflow with `guest: true` if it is not running. The workflow sets history retention to 2 days and keeps it there, including across continue-as-new.
4. The API sets the session cookie and returns the user's settings, with `guest: true`.

## Sessions

- The session is a cookie signed with a server secret. It holds only the user's workflow id, is `HttpOnly` and `SameSite=Lax`, and is `Secure` when served over HTTPS.
- All data endpoints are under `/api/me/...` and act only on the workflow in the session. A user can never pass someone else's id.
- Without a valid session they return 401.

## Rate limiting
Each backend instance limits password and guest sign-in attempts per client IP address with a sliding window. The limit is configuration:

| Setting | Default | Meaning |
|---|---|---|
| `LOGIN_RATE_LIMIT_ATTEMPTS` | 10 (30 on Kubernetes) | Attempts allowed per IP address within the window; 0 turns the limit off |
| `LOGIN_RATE_LIMIT_WINDOW_SECONDS` | 60 | Length of the window in seconds |

When the limit is reached the API answers 429 with a `Retry-After` header. This limit slows down guessing across many usernames. The per-account lockout above is the hard limit on guessing one account's password.

## Configuration

| Setting | Purpose |
|---|---|
| `SESSION_SECRET` | Key that signs session cookies. It must be the same on every backend replica. |
| `SESSION_MAX_AGE_HOURS` | Session lifetime in hours (default 24). |
| `SESSION_HTTPS_ONLY` | Send the cookie only over HTTPS. |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Google OAuth client. Google sign-in is offered only when both are set. |
| `GOOGLE_ALLOWED_EMAILS` | Optional comma-separated allow list for Google accounts. |
| `PUBLIC_BASE_URL` | Base of the Google redirect URI (`<PUBLIC_BASE_URL>/api/auth/google/callback`). |
| `LOGIN_RATE_LIMIT_ATTEMPTS`, `LOGIN_RATE_LIMIT_WINDOW_SECONDS` | See [Rate limiting](#rate-limiting). |

The lockout rule (10 failures, 10 minutes) and the password length (5 to 128 characters) are fixed in the code.

# Sight reading

The home screen has a second game, **Sight Reading**, next to **Name the note**. It shows a short piano piece at the user's grade (the grade in their settings) for them to play.

## Choosing a piece

The screen offers:

- **A new piece** at the user's grade.
- **The pieces played in the last 7 days**, most recently played first, each with its title, grade and the date it was last played. Any of them can be played again. Older pieces are no longer listed, but the user is still never given one of them as a new piece.

## A new piece

1. If one of the user's pieces is still being composed, that piece is used again; a user never has two being composed at once.
2. Otherwise the backend looks for a finished piece at the user's grade that they haven't been shown. Pieces are shared: any user's piece can be given to another user at the same grade. If there is one, it is added to the user's pieces and shown.
3. Otherwise a new piece is composed for them (see [Composer service](#composer-service)). Composing takes a minute or two. Meanwhile a status line scrolls along the bottom of the screen with what the AI might be doing ("Choosing a key…", "Counting beats…"), and the piece opens as soon as it is ready. The user can go back to the home screen while they wait.

## Playing a piece

- The piece is shown in landscape. The app goes full screen and locks the screen to landscape where the browser allows it (Android, when the piece opens straight after a tap). Elsewhere, including on iPhones, a phone held upright shows a hint to turn it sideways.
- The whole score is fitted into the screen below the title bar, so nothing needs scrolling.
- The music is sized for reading, not scaled to fit: the staff is about 7 mm tall on screen, the usual size for performers. On a larger screen it grows, up to 9 mm, if the piece still needs no more lines and fits the screen. On a small screen it shrinks to 6.5 or 6 mm if that makes it fit; otherwise the score scrolls, rather than going below 6 mm.
- The piece goes on as few lines as its bars fit at that size: at most 4 bars a line, shared evenly (8 bars as 4 + 4, or 3 + 3 + 2 on a narrower screen), with busier bars given more room. Every line is stretched to the full width.
- The screen stays on until the user taps **Finished**.
- The user has 30 seconds to look through the piece; a countdown shows the time left. Then the screen flashes once, and the music stays up until **Finished**.
- **Finished** returns to the piece list.
- Opening a piece to play (new or from the list) puts it at the top of the list and keeps it for another 7 days. So a piece played 5 days ago can be played again, and stays listed and available for 7 days from then.

## How pieces are kept

The backend and the composer are in separate Temporal namespaces: `music-sight-reading` for the users' workflows and `music-composer` for the pieces. The backend never connects to the composer's namespace: it calls the composer's Nexus service through the `music-composer` endpoint. The user's workflow picks new pieces and keeps the index; the API fetches the pieces themselves with standalone Nexus operations, so no score passes through the user's workflow or its history.

1. **A new piece** is an update to the user's workflow, `request_piece`, which returns the piece's index entry:
   - if the user's latest piece is still being composed, `get_piece` is asked for its metadata only (no MusicXML); if it is still composing or now ready, it is returned again;
   - otherwise `find_piece` looks for a ready piece at the user's grade that they haven't been shown;
   - otherwise `start_piece` starts a new piece, and the client asks again every 5 seconds until it is ready.

   A ready piece is then opened as below. If a cached piece has expired by the time it is opened, the API asks the workflow for another once.
2. **Opening a piece the user already has** (from the list, while waiting for one to be composed, or just picked): the API checks with the `get_tunes` query that it is one of the user's pieces, then `get_piece` (standalone) returns its details and, once it is ready, its MusicXML.
3. **Whenever a ready piece is returned** (the user is about to play it): `keep_piece` (standalone) keeps it for another 7 days, and the API sends the user's workflow the `piece_opened` signal, which refreshes the index entry and moves the piece to the top of the index, stamped with the time it was shown. If `keep_piece` fails the piece is still shown. `piece_opened` is also sent when a piece's status has changed (failed or expired), but not while it is still composing, so polling writes nothing to the user's workflow history.

The user's workflow keeps only an index of the pieces each user has been shown, most recently shown first, up to 50: each piece's name and run ID (to find it again), grade, title, time signature, number of bars, when it was composed, when it expires, when it was shown, and its last known status. It never sees the MusicXML; the score is fetched from the composer by the API each time and passed straight back to the client. The API lists only the entries shown in the last 7 days, and every piece it lists is still kept by the composer; the whole index is passed to `find_piece` as the pieces to leave out.

Each piece is identified by its name and its workflow's run ID, because a name is reused once its piece expires. A piece that has expired is shown as expired in the list.

Pieces are started on their own, not tied to the user's workflow, so each runs its full 7 days (and 7 more from each time any user plays it) whatever happens to that user. The pieces form a cache that every user benefits from.

# Composer service

The composer writes short, original piano pieces for sight-reading practice. It is a separate Temporal worker (`composer/`), in its own namespace and on its own task queue (both `music-composer`), so it can be deployed and scaled apart from the backend. Its command-line tool can also start and fetch pieces directly.

## Nexus service

Other namespaces use the composer only through its Nexus service, `ComposerService`, behind the Nexus endpoint `music-composer`. On Temporal Cloud the endpoint accepts calls only from `music-sight-reading`. All four operations answer at once:

| Operation | Input | Result |
|---|---|---|
| `find_piece` | a grade, and the pieces to leave out (name and run ID) | a ready piece at that grade, or none |
| `start_piece` | a grade and `keep_days` | the new piece's name, run ID, grade and creation time; it starts as `composing` |
| `get_piece` | a piece's name and run ID, and whether to include the MusicXML | the piece's details (as the `get_piece` query below), or none once it has expired |
| `keep_piece` | a piece's name and run ID, and `keep_days` | whether it was kept: it signals the piece workflow to keep the piece for `keep_days` from now; false once the piece has expired |

`start_piece` starts the piece workflow on its own, so the piece is not cancelled with the caller. A Nexus request can arrive more than once; `start_piece` returns the piece it started the first time rather than starting another.

`find_piece` lists the running piece workflows once. Each piece keeps its grade, creation time and status (`composing` or `ready`) in its memo, so the listing alone shows which pieces are ready at which grade.

## Piece workflow

Each piece is one workflow, `PieceWorkflow`, with the ID `piece-<name>`.

| Input | Meaning |
|---|---|
| `grade` | ABRSM piano grade, 1 to 8: the same grades the trainer uses. |
| `name` | Three lower-case letters or digits that identify the piece. Starting a second piece with a name that is still running is refused. |
| `keep_days` | How long the piece stays available after it starts. Default 7 days. |

The workflow records its creation date, picks a key and a time signature allowed at the grade, and composes the piece. It keeps its grade, creation date and status in its memo, and its title once the piece is ready. It then keeps the piece until it expires, `keep_days` after it started, and completes. The signal `keep` (with a number of days) moves the expiry to that many days from now, never earlier than it was; the `keep_piece` operation sends it. If the piece can't be composed, the workflow fails straight away.

The query `get_piece` returns the name, grade, creation and expiry dates, the status (`composing`, `ready` or `failed`), the title, key, time signature and number of bars, the model used, the reason for a failure, and the MusicXML once the piece is ready. Temporal answers the query after the workflow has closed too, for as long as the namespace keeps its history.

## Composing with an AI agent

The piece is written by an agent built with [Pydantic AI](https://ai.pydantic.dev/), made durable with Pydantic AI's Temporal integration (`TemporalDurability`):

- The agent loop runs inside the workflow, and each request to the model runs as a Temporal activity. If the worker restarts mid-piece, the workflow resumes from the last completed model request rather than starting again.
- The agent has explicit instructions: the musical rules (original music, a complete phrase ending in the home key, playable for the grade), the limits of the grade and every grade below it, and how the MusicXML must be laid out.
- Each piece gets a theme, picked at random from a list of varied subjects and moods (`composer/composer/themes.py`), and its title and character come from it. Whoever starts the piece passes in the titles of the 30 most recent pieces, and the agent is told to choose a title that is none of them and doesn't reuse their main words. A title that matches one exactly is sent back to the model to change.
- Every reply is checked before it is accepted. It must be one well-formed MusicXML piano part on two staves, with the right number of bars for the grade, the requested key and time signature, a title that isn't already taken, and every voice on each staff filling every bar exactly. A failing reply goes back to the model with the list of problems, up to 4 times. If a run still has no valid score, the workflow starts a fresh run, up to 3 runs in all.
- A failed model request is retried up to 5 times with backoff. Errors that another attempt can't fix (a rejected or missing API key, an unknown model, an exhausted quota) fail the piece at once.

The grade limits paraphrase the usual progression of ABRSM sight-reading tests. They are not ABRSM's text, so check them against the current syllabus.

Each piece is in one key and one time signature, picked at random from those its grade allows. A grade allows **its own key signatures and time signatures and all those of the grades below it**: a grade 5 piece may be in any key from grades 1 to 5, so anything from no sharps or flats up to four of either. The validator rejects a score in any other key or time signature.

| Grade | Bars | Key signatures added at this grade | Most sharps / flats in the key signature | Time signatures |
|---|---|---|---|---|
| 1 (with Initial) | 4 | none: C major, A minor · 1♯: G major · 1♭: F major, D minor | 1♯ / 1♭ | 4/4, 2/4, 3/4 |
| 2 | 4 to 6 | 1♯: E minor · 2♯: D major · 2♭: G minor | 2♯ / 2♭ | as grade 1 |
| 3 | 6 to 8 | 2♯: B minor · 3♯: A major · 2♭: B♭ major · 3♭: E♭ major | 3♯ / 3♭ | adds 3/8 |
| 4 | 8 | none | 3♯ / 3♭ | adds 6/8 |
| 5 | 8 | 3♯: F♯ minor · 4♯: E major · 3♭: C minor · 4♭: A♭ major | 4♯ / 4♭ | as grade 4 |
| 6 | 8 | 4♯: C♯ minor · 4♭: F minor | 4♯ / 4♭ | adds 9/8, 5/8, 5/4 |
| 7 | 8 | none | 4♯ / 4♭ | adds 7/8, 7/4 |
| 8 | 8 | 5♯: B major · 5♭: D♭ major | 5♯ / 5♭ | adds 12/8 |

The sharps and flats limit the **key signature**. Notes inside the piece may still carry their own accidentals where the grade allows them: at grade 1 only the raised leading note in a minor key, from grade 3 chromatic passing notes, and more chromatic writing from grade 5. The keys are the same as in [the table of scales](#table-of-scales-used-for-each-grade), which the note game uses too.

## Composer configuration

| Setting | Purpose |
|---|---|
| `COMPOSER_MODEL` | Pydantic AI model id, `<provider>:<model>`. Default `anthropic:claude-opus-5-5`; `openai:<model>` also works. |
| `ANTHROPIC_API_KEY`, `OPENAI_API_KEY` | The key for the model's provider. Set it in `.env` locally, or in the `composer-llm` Secret on Kubernetes. Never commit it. |
| `COMPOSER_TASK_QUEUE` | Task queue for the composer (default `music-composer`); the Nexus endpoint targets it. |
| `TEMPORAL_*` | The composer's own Temporal connection: namespace `music-composer` (`music-composer.<account>` on Temporal Cloud). In Docker Compose, `COMPOSER_TEMPORAL_PROFILE` and `COMPOSER_TEMPORAL_*` set it apart from the backend's. |
| `COMPOSER_NEXUS_ENDPOINT` | Read by the backend: the Nexus endpoint that reaches the composer (default `music-composer`). |

`scripts/setup-temporal.sh` creates the two namespaces and the Nexus endpoint when they are missing, on a dev server or self-hosted cluster (`temporal` CLI) or on Temporal Cloud (the Temporal CLI's `temporal cloud` extension), where they are created in the project named by `TEMPORAL_PROJECT` (default: the account's default project).
