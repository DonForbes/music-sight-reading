#!/bin/sh
# Create the Temporal namespaces and the Nexus endpoint the app needs, when they don't exist yet.
# Safe to run again: anything that already exists is left as it is.
#
#   music-sight-reading   the backend: one UserWorkflow per user
#   music-composer        the composer: one PieceWorkflow per piece, with an Int search attribute
#                         `grade` (the piece's grade) so find_piece can list pieces of one grade
#   Nexus endpoint music-composer -> task queue music-composer in music-composer, callable from
#                                    music-sight-reading
#
# The endpoint's description, the full API of the composer's Nexus service as shown in the
# Temporal UI, comes from composer/nexus-endpoint.md; running the script again refreshes it.
#
# Usage:
#   scripts/setup-temporal.sh dev   [--address localhost:7233]
#       A dev server or self-hosted cluster, with the temporal CLI.
#   scripts/setup-temporal.sh cloud --account <account id> [--project <name or id>] [--region <region>]
#                                   [--api-key-name <name>] [--composer-service-account <name>]
#                                   [--composer-api-key-name <name>] [--composer-secret-file <env file>]
#                                   [--auth-method api_key|mtls [--ca-certificate-file <pem>]]
#       Temporal Cloud, with the Temporal CLI's cloud extension (`brew install temporalio/brew/temporal-cloud`,
#       then sign in with `temporal cloud login`). New namespaces and the endpoint go in the project
#       (TEMPORAL_PROJECT, default "default": the account's default project). --region, and for mTLS
#       --ca-certificate-file, are only needed when a namespace has to be created. It checks that the
#       backend's API key (--api-key-name, TEMPORAL_API_KEY_NAME) can use the backend's namespace, and
#       makes sure the composer has a service account of its own (COMPOSER_SERVICE_ACCOUNT_NAME, default
#       music-composer-service-account) with write access to its namespace only. The composer's API key
#       (COMPOSER_API_KEY_NAME, default music-composer-api-key) is created in the Cloud UI: the script
#       says how, then asks for it and saves it in --composer-secret-file (the composer's Secret).
#
# Names can be changed with SIGHT_READING_NAMESPACE, COMPOSER_NAMESPACE, COMPOSER_NEXUS_ENDPOINT,
# COMPOSER_TASK_QUEUE, RETENTION_DAYS (default 30) and, on Temporal Cloud, TEMPORAL_PROJECT,
# TEMPORAL_API_KEY_NAME, COMPOSER_SERVICE_ACCOUNT_NAME and COMPOSER_API_KEY_NAME.
#
# If it seems stuck, run it with --debug (or DEBUG=1, e.g. `DEBUG=1 make temporal-setup-cloud`): every
# temporal command is shown with how long it took, its exit status and its output. A Cloud call that
# takes longer than TEMPORAL_COMMAND_TIMEOUT (default 10m) is stopped.
set -eu

SIGHT_READING_NAMESPACE=${SIGHT_READING_NAMESPACE:-music-sight-reading}
COMPOSER_NAMESPACE=${COMPOSER_NAMESPACE:-music-composer}
ENDPOINT=${COMPOSER_NEXUS_ENDPOINT:-music-composer}
TASK_QUEUE=${COMPOSER_TASK_QUEUE:-music-composer}
RETENTION_DAYS=${RETENTION_DAYS:-30}
# DEBUG=1 (or --debug) shows every temporal command, how long it took and what it printed.
DEBUG=${DEBUG:-}
# How long one Temporal Cloud call may take before it is stopped (creating a namespace waits for it).
COMMAND_TIMEOUT=${TEMPORAL_COMMAND_TIMEOUT:-10m}
export DEBUG COMMAND_TIMEOUT
# The endpoint's description, shown in the Temporal UI: the full API of the composer's Nexus service.
# It lives with the composer's code; the Compose setup container mounts it at the same relative path.
DESCRIPTION_FILE=${COMPOSER_ENDPOINT_DESCRIPTION:-$(dirname "$0")/../composer/nexus-endpoint.md}
# The search attribute the composer sets on each PieceWorkflow (composer/composer/models.py: GRADE).
GRADE_SEARCH_ATTRIBUTE=grade

usage() {
  # The comment block at the top of this file, whatever its length.
  sed -n '2,/^set -eu$/{/^#/p;}' "$0" | sed 's/^# \{0,1\}//'
  exit "${1:-0}"
}

say() { printf '%s\n' "$*"; }

# Debug output goes to file descriptor 3, a copy of stderr, so it shows even where the script hides
# a command's output with >/dev/null 2>&1.
exec 3>&2
debug() { [ -z "${DEBUG:-}" ] || printf 'debug: %s\n' "$*" >&3; }

# Every `temporal` command the script runs goes through here. Standard input is closed, so a prompt
# fails at once instead of waiting unseen; Cloud calls get a timeout, so a stuck call fails instead
# of hanging. Other calls (dev mode) skip the CLI's config file: a profile there with credentials,
# such as the login `temporal cloud login` saves in the default profile, would turn on TLS against
# a plain-text dev server. Cloud calls need that file, as the login lives there. With DEBUG=1 each
# call is shown with its exit status, how long it took and its output.
temporal_cli() {
  if [ "$1" = cloud ]; then
    set -- "$@" --command-timeout "${COMMAND_TIMEOUT:-10m}"
  else
    set -- "$@" --disable-config-file
  fi
  if [ -z "${DEBUG:-}" ]; then
    command temporal "$@" </dev/null
    return
  fi
  debug "run:  temporal $*"
  _started=$(date +%s) _output=$(mktemp) _status=0
  command temporal "$@" </dev/null >"$_output" 2>&3 || _status=$?
  debug "exit $_status after $(($(date +%s) - _started))s"
  head -n 20 "$_output" | sed 's/^/debug:   | /' >&3
  [ "$(wc -l <"$_output")" -le 20 ] || debug "  | ... ($(wc -l <"$_output" | tr -d ' ') lines)"
  cat "$_output"
  rm -f "$_output"
  return "$_status"
}

setup_dev() {
  address=${TEMPORAL_ADDRESS:-localhost:7233}
  while [ $# -gt 0 ]; do
    case $1 in
      --address) address=$2; shift 2 ;;
      --debug) DEBUG=1; export DEBUG; shift ;;
      -h|--help) usage ;;
      *) say "Unknown option: $1"; usage 1 ;;
    esac
  done
  command -v temporal >/dev/null || { say "The temporal CLI is needed: https://docs.temporal.io/cli"; exit 1; }

  for namespace in "$SIGHT_READING_NAMESPACE" "$COMPOSER_NAMESPACE"; do
    if temporal_cli operator namespace describe --address "$address" --namespace "$namespace" >/dev/null 2>&1; then
      say "exists:  namespace $namespace"
    else
      temporal_cli operator namespace create --address "$address" --namespace "$namespace" --retention "${RETENTION_DAYS}d" >/dev/null
      say "created: namespace $namespace"
    fi
  done

  # Listed first so a repeat says it exists; a server that can't list them still gets the create.
  if temporal_cli operator search-attribute list --address "$address" --namespace "$COMPOSER_NAMESPACE" 2>/dev/null |
    grep -Eq "(^|[^A-Za-z0-9_])$GRADE_SEARCH_ATTRIBUTE([^A-Za-z0-9_]|\$)"; then
    say "exists:  search attribute $GRADE_SEARCH_ATTRIBUTE in $COMPOSER_NAMESPACE"
  else
    temporal_cli operator search-attribute create --address "$address" --namespace "$COMPOSER_NAMESPACE" \
      --name "$GRADE_SEARCH_ATTRIBUTE" --type Int >/dev/null
    say "created: search attribute $GRADE_SEARCH_ATTRIBUTE (Int) in $COMPOSER_NAMESPACE"
  fi

  # A dev server or self-hosted cluster has no per-endpoint caller allow list.
  if temporal_cli operator nexus endpoint get --address "$address" --name "$ENDPOINT" >/dev/null 2>&1; then
    say "exists:  Nexus endpoint $ENDPOINT"
    temporal_cli operator nexus endpoint update --address "$address" --name "$ENDPOINT" \
      --description-file "$DESCRIPTION_FILE" >/dev/null
    say "updated: Nexus endpoint $ENDPOINT description"
  else
    temporal_cli operator nexus endpoint create --address "$address" --name "$ENDPOINT" \
      --target-namespace "$COMPOSER_NAMESPACE" --target-task-queue "$TASK_QUEUE" \
      --description-file "$DESCRIPTION_FILE" >/dev/null
    say "created: Nexus endpoint $ENDPOINT -> $COMPOSER_NAMESPACE / $TASK_QUEUE"
  fi
}

# Runs a `temporal cloud ... get` and prints its JSON; on failure, says what couldn't be read (the CLI
# has already printed why) and fails. Callers run it in $(...) and add `|| exit 1`.
cloud_json() {
  what=$1
  shift
  temporal_cli cloud "$@" -o json || { say "Couldn't read $what from Temporal Cloud (see the error above)." >&2; return 1; }
}

# Runs a `temporal cloud ... list` through every page and prints one JSON object holding all the items
# (e.g. {"ApiKeys": [...]}): an account can have many more than fit on a page. Fails like cloud_json.
cloud_list() {
  python3 - "$@" <<'PY'
import json, os, subprocess, sys, time
what, args = sys.argv[1], sys.argv[2:]
debug = os.environ.get("DEBUG")
merged, token = {}, ""
for _ in range(500):
    command = ["temporal", "cloud", *args, "-o", "json", "--page-size", "100"] + (["--page-token", token] if token else [])
    command += ["--command-timeout", os.environ.get("COMMAND_TIMEOUT", "10m")]
    if debug:
        sys.stderr.write("debug: run:  " + " ".join(command) + "\n")
        started = time.time()
    # No standard input, so a prompt fails at once instead of waiting unseen (see temporal_cli).
    result = subprocess.run(command, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    if debug:
        sys.stderr.write(f"debug: exit {result.returncode} after {time.time() - started:.0f}s, {len(result.stdout)} bytes\n")
    if result.returncode != 0:
        sys.stderr.write(result.stderr)
        sys.exit(f"Couldn't read {what} from Temporal Cloud (see the error above).")
    try:
        page = json.loads(result.stdout)
    except ValueError:
        sys.exit(f"Temporal Cloud returned {what} as output that is not JSON.")
    for key, value in page.items():
        if isinstance(value, list):
            merged.setdefault(key, []).extend(value)
    token = page.get("NextPageToken") or page.get("nextPageToken") or ""
    if not token:
        break
print(json.dumps(merged))
PY
}

# Reads JSON on stdin with a small Python program, failing with a message if it isn't valid JSON.
read_json() {
  python3 -c "
import json, sys
try:
    data = json.load(sys.stdin)
except ValueError:
    sys.exit('Temporal Cloud returned output that is not JSON.')
$1
" "$2"
}

# Python helpers shared by the readers below: every object in a JSON document, and a field looked up
# on an object or its "spec".
JSON_HELPERS='
def objects(node):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from objects(value)
    elif isinstance(node, list):
        for value in node:
            yield from objects(value)
def field(node, *names):
    for source in (node, node.get("spec") if isinstance(node.get("spec"), dict) else {}):
        for name in names:
            if source.get(name):
                return str(source[name])
    return ""
'

# The ID of the Temporal Cloud project with this name (or ID); nothing for the default project.
project_id() {
  case $1 in
    ""|default) return 0 ;;
  esac
  listing=$(cloud_list "the projects" project list) || return 1
  printf '%s' "$listing" | read_json "$JSON_HELPERS"'
wanted = sys.argv[1]
for project in objects(data):
    ids = [field(project, "id", "projectId", "project_id")]
    if ids[0] and wanted in ids + [field(project, "name", "displayName", "display_name")]:
        print(ids[0])
        break
' "$1"
}

# The owner of the Temporal Cloud API key with this display name (or ID), as "service-account <id>"
# or "user <id>"; "unknown" when the key's owner can't be told; nothing when there is no such key.
api_key_owner() {
  listing=$(cloud_list "the API keys" apikey list) || return 1
  printf '%s' "$listing" | read_json "$JSON_HELPERS"'
wanted = sys.argv[1]
for key in objects(data):
    if wanted in (field(key, "displayName", "display_name"), field(key, "id", "keyId", "key_id")):
        owner_type = field(key, "ownerType", "owner_type").lower()
        owner_id = field(key, "ownerId", "owner_id")
        kind = "service-account" if "service" in owner_type else "user" if "user" in owner_type else ""
        print(f"{kind} {owner_id}" if kind and owner_id else "unknown")
        break
' "$1"
}

# The ID of the API key with this display name owned by the given service account, if any.
service_account_key() {
  listing=$(cloud_list "service account $1's API keys" apikey list --service-account-id "$1") || return 1
  printf '%s' "$listing" | read_json "$JSON_HELPERS"'
wanted = sys.argv[1]
for key in objects(data):
    if field(key, "displayName", "display_name") == wanted:
        print(field(key, "id", "keyId", "key_id") or "?")
        break
' "$2"
}

# The ID of the service account with this name (or ID), if any.
service_account_id() {
  listing=$(cloud_list "the service accounts" service-account list) || return 1
  printf '%s' "$listing" | read_json "$JSON_HELPERS"'
wanted = sys.argv[1]
for account in objects(data):
    account_id = field(account, "id")
    if account_id and wanted in (account_id, field(account, "name", "displayName", "display_name")):
        print(account_id)
        break
' "$1"
}

# What a service account may do in a namespace: "account" (an owner or admin account role, which
# covers every namespace), "scoped <namespace> <permission>" (limited to that one namespace), its
# permission there ("admin", "write" or "read"), or "none".
service_account_access() {
  account=$(cloud_json "service account $1" service-account get --service-account-id "$1") || return 1
  printf '%s' "$account" | read_json "$JSON_HELPERS"'
namespace = sys.argv[1]
def plain(value):
    """ROLE_ADMIN, PERMISSION_WRITE, finance-admin ... as admin, write, finance_admin."""
    value = str(value or "").lower().replace("-", "_")
    for prefix in ("role_", "permission_"):
        value = value.removeprefix(prefix)
    return value
def permission(entry):
    if isinstance(entry, dict):
        inner = entry.get("access") if isinstance(entry.get("access"), dict) else entry
        return plain(inner.get("permission"))
    return plain(entry)
found = "none"
for node in objects(data):
    for key in ("namespaceScopedAccess", "namespace_scoped_access"):
        scoped = node.get(key)
        if isinstance(scoped, dict):
            print("scoped", scoped.get("namespace", "?"), permission(scoped) or "none"); sys.exit()
    for key in ("accountAccess", "account_access"):
        access = node.get(key)
        if isinstance(access, dict) and plain(access.get("role")) in ("owner", "admin"):
            print("account"); sys.exit()
    for key in ("namespaceAccesses", "namespace_accesses"):
        access = node.get(key)
        entries = []
        if isinstance(access, dict) and namespace in access:
            entries = [access[namespace]]
        elif isinstance(access, list):
            entries = [e for e in access if isinstance(e, dict) and e.get("namespace") == namespace]
        for entry in entries:
            p = permission(entry)
            if p == "admin" or (p == "write" and found != "admin") or (p == "read" and found == "none"):
                found = p
print(found)
' "$2"
}

# Checks, without changing anything, that the backend's API key can use the backend's namespace.
check_backend_key() {
  key_name=$1 namespace=$2
  [ -n "$key_name" ] || return 0
  owner=$(api_key_owner "$key_name") || exit 1
  owner_type=${owner%% *} owner_id=${owner#* }
  case $owner_type in
    "") say "warning: no Temporal Cloud API key called $key_name, the backend's key (TEMPORAL_API_KEY_NAME)" ;;
    service-account)
      access=$(service_account_access "$owner_id" "$namespace") || exit 1
      case $access in
        account|admin|write|"scoped $namespace admin"|"scoped $namespace write")
          say "backend: API key $key_name can use $namespace ($access)" ;;
        *) say "warning: API key $key_name (service account $owner_id) can't write to $namespace ($access)" ;;
      esac ;;
    *) say "backend: API key $key_name belongs to a user ($owner_id); check their access to $namespace in the UI" ;;
  esac
}

# Saves an API key, read from stdin so it never appears in a command line, as TEMPORAL_API_KEY in an
# env file: an existing key line is replaced and everything else kept. Only you can read the file.
save_api_key() {
  # The program goes in -c, so standard input is left for the key.
  python3 -c '
import os, sys
path = sys.argv[1]
key = sys.stdin.readline().strip()
if not key:
    sys.exit("No key given.")
lines = open(path).read().splitlines() if os.path.exists(path) else []
kept = [line for line in lines if not line.startswith("TEMPORAL_API_KEY=")]
fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w") as f:
    f.write("\n".join(kept + ["TEMPORAL_API_KEY=" + key]) + "\n")
os.chmod(path, 0o600)
' "$1"
}

# Whether an env file already holds a TEMPORAL_API_KEY with a value.
has_api_key() {
  [ -f "$1" ] && grep -q '^TEMPORAL_API_KEY=.' "$1"
}

# Asks for the composer's API key and saves it in its Secret's env file, when the file has none yet
# and someone is at the terminal: the key is created in the Cloud UI and shown only once.
ask_for_composer_key() {
  file=$1 key_name=$2
  [ -n "$file" ] || return 0
  if has_api_key "$file"; then
    say "saved:   the composer's API key is in $file"
    return 0
  fi
  if [ ! -t 0 ]; then
    say "  Then save it in $file as TEMPORAL_API_KEY=<the key>, or run this again to be asked for it."
    return 0
  fi
  # Echo goes off before the prompt appears, so even a paste that arrives at once isn't shown.
  stty -echo 2>/dev/null || true
  printf 'Paste %s to save it in %s (hidden), or press Enter to skip: ' "$key_name" "$file"
  IFS= read -r key || key=""
  stty echo 2>/dev/null || true
  printf '\n'
  if [ -z "$key" ]; then
    say "skipped: run this again to save it, or put it in $file as TEMPORAL_API_KEY=<the key>"
    return 0
  fi
  printf '%s\n' "$key" | save_api_key "$file"
  key=""
  say "saved:   the composer's API key in $file (only you can read it). Deploy it with: make k8s-apply"
}

# Makes sure the composer has a service account of its own with write access to its namespace, and
# gets its API key into the composer's Secret: the CLI can only create keys for the person signed in,
# so the key is created in the Cloud UI and pasted here.
ensure_composer_account() {
  account_name=$1 key_name=$2 namespace=$3 secret_file=${4:-}
  id=$(service_account_id "$account_name") || exit 1
  if [ -z "$id" ]; then
    # Scoped to the composer's namespace: it can use that and nothing else. (A plain `create` must
    # also be given an account role, which reaches further than the composer needs.)
    temporal_cli cloud service-account create-namespace-scoped --auto-confirm --name "$account_name" \
      --namespace "$namespace" --namespace-permission write \
      --description "The music-composer worker: write access to $namespace only." --idempotent >/dev/null
    id=$(service_account_id "$account_name") || exit 1
    [ -n "$id" ] || { say "Created service account $account_name but can't find it (see: temporal cloud service-account list)"; exit 1; }
    say "created: service account $account_name ($id), write access to $namespace only"
  else
    access=$(service_account_access "$id" "$namespace") || exit 1
    case $access in
      account|admin|write|"scoped $namespace admin"|"scoped $namespace write")
        say "exists:  service account $account_name ($id) can use $namespace ($access)" ;;
      "scoped $namespace "*)
        temporal_cli cloud service-account update --auto-confirm --service-account-id "$id" --namespace-permission write --idempotent >/dev/null
        say "granted: service account $account_name write access to $namespace (had: ${access##* })" ;;
      scoped*)
        say "Service account $account_name is limited to another namespace (${access#scoped }) and can't be given"
        say "$namespace: choose another name with COMPOSER_SERVICE_ACCOUNT_NAME."
        exit 1 ;;
      none|read)
        temporal_cli cloud service-account update --auto-confirm --service-account-id "$id" \
          --namespace-access "$namespace=write" --idempotent >/dev/null
        say "granted: service account $account_name write access to $namespace (had: $access)" ;;
      *) say "Unexpected access '$access' for service account $account_name: nothing changed."; exit 1 ;;
    esac
  fi

  key_id=$(service_account_key "$id" "$key_name") || exit 1
  if [ -n "$key_id" ]; then
    say "exists:  API key $key_name for $account_name"
  elif ! has_api_key "$secret_file"; then
    say ""
    say "To do: give the composer its API key. The CLI can only create keys for you, not a service account,"
    say "so in the Temporal Cloud UI open Settings > Service accounts > $account_name and create an API key"
    say "named $key_name. It is shown once: copy it."
  fi
  ask_for_composer_key "$secret_file" "$key_name"
}
# Makes sure the composer's namespace on Temporal Cloud has the Int search attribute `grade`.
# Some versions of the cloud extension fail with "already exists" even with --idempotent, so when
# create fails, an existing Int attribute of that name counts as ready; anything else (another type,
# no access) stops with the CLI's error.
ensure_grade_search_attribute() {
  if output=$(temporal_cli cloud namespace search-attribute create --auto-confirm --namespace "$1" \
    --name "$GRADE_SEARCH_ATTRIBUTE" --type Int --idempotent 2>&1); then
    say "ready:   search attribute $GRADE_SEARCH_ATTRIBUTE (Int) in $1"
  elif temporal_cli cloud namespace get --namespace "$1" -o json 2>/dev/null |
    grep -q "\"$GRADE_SEARCH_ATTRIBUTE\": *\"SEARCH_ATTRIBUTE_TYPE_INT\""; then
    say "exists:  search attribute $GRADE_SEARCH_ATTRIBUTE (Int) in $1"
  else
    printf '%s\n' "$output" >&2
    say "Couldn't add the search attribute $GRADE_SEARCH_ATTRIBUTE (Int) to $1 (see the error above)."
    exit 1
  fi
}

setup_cloud() {
  account="" project=${TEMPORAL_PROJECT:-default} region="" auth_method=api_key ca_file=""
  key_name=${TEMPORAL_API_KEY_NAME:-}
  composer_account=${COMPOSER_SERVICE_ACCOUNT_NAME:-music-composer-service-account}
  composer_key=${COMPOSER_API_KEY_NAME:-music-composer-api-key}
  composer_secret_file=${COMPOSER_SECRET_FILE:-}
  while [ $# -gt 0 ]; do
    case $1 in
      --account) account=$2; shift 2 ;;
      --project) project=$2; shift 2 ;;
      --api-key-name) key_name=$2; shift 2 ;;
      --composer-service-account) composer_account=$2; shift 2 ;;
      --composer-api-key-name) composer_key=$2; shift 2 ;;
      --composer-secret-file) composer_secret_file=$2; shift 2 ;;
      --region) region=$2; shift 2 ;;
      --auth-method) auth_method=$2; shift 2 ;;
      --ca-certificate-file) ca_file=$2; shift 2 ;;
      --debug) DEBUG=1; export DEBUG; shift ;;
      -h|--help) usage ;;
      *) say "Unknown option: $1"; usage 1 ;;
    esac
  done
  [ -n "$account" ] || { say "--account is required (the suffix of your namespaces, e.g. a2dd6)"; exit 1; }
  command -v temporal >/dev/null && temporal_cli cloud whoami >/dev/null 2>&1 || {
    say "The Temporal CLI's cloud extension is needed, signed in:"
    say "  brew install temporalio/brew/temporal-cloud && temporal cloud login"
    exit 1
  }

  # New namespaces and the endpoint are created in the project; "default" is the account's default.
  set --
  if [ "$project" != default ] && [ -n "$project" ]; then
    id=$(project_id "$project") || exit 1
    [ -n "$id" ] || { say "No Temporal Cloud project called $project (see: temporal cloud project list)"; exit 1; }
    set -- --project-id "$id"
    say "project: $project ($id)"
  else
    say "project: the account's default project"
  fi

  for name in "$SIGHT_READING_NAMESPACE" "$COMPOSER_NAMESPACE"; do
    if temporal_cli cloud namespace get --namespace "$name.$account" >/dev/null 2>&1; then
      # Left where it is: moving it between projects is `temporal cloud namespace move-to-project`.
      say "exists:  namespace $name.$account"
      continue
    fi
    [ -n "$region" ] || { say "Namespace $name.$account doesn't exist: rerun with --region (see: temporal cloud region list)"; exit 1; }
    case $auth_method in
      api_key) auth="--api-key-auth-enabled" ;;
      mtls)
        [ -n "$ca_file" ] || { say "mTLS needs --ca-certificate-file <pem>"; exit 1; }
        auth="--mtls-auth-enabled --ca-certificate-file $ca_file" ;;
      *) say "Unknown --auth-method $auth_method (api_key or mtls)"; exit 1 ;;
    esac
    # Waits until the namespace is created; --idempotent makes a repeat harmless.
    # shellcheck disable=SC2086 # $auth is two or three separate flags
    temporal_cli cloud namespace create --auto-confirm --name "$name" --region "$region" --retention-days "$RETENTION_DAYS" \
      $auth --idempotent "$@" >/dev/null
    say "created: namespace $name.$account"
  done
  ensure_grade_search_attribute "$COMPOSER_NAMESPACE.$account"

  if temporal_cli cloud nexus endpoint get --name "$ENDPOINT" >/dev/null 2>&1; then
    say "exists:  Nexus endpoint $ENDPOINT"
    temporal_cli cloud nexus endpoint update --auto-confirm --name "$ENDPOINT" --description-file "$DESCRIPTION_FILE" --idempotent >/dev/null
    say "updated: Nexus endpoint $ENDPOINT description"
    temporal_cli cloud nexus endpoint allowed-namespace add --auto-confirm --name "$ENDPOINT" \
      --namespace "$SIGHT_READING_NAMESPACE.$account" --idempotent >/dev/null
    say "allowed: $SIGHT_READING_NAMESPACE.$account may call $ENDPOINT"
  else
    temporal_cli cloud nexus endpoint create --auto-confirm --name "$ENDPOINT" \
      --target-namespace "$COMPOSER_NAMESPACE.$account" --target-task-queue "$TASK_QUEUE" \
      --allow-namespace "$SIGHT_READING_NAMESPACE.$account" --description-file "$DESCRIPTION_FILE" --idempotent "$@" >/dev/null
    say "created: Nexus endpoint $ENDPOINT -> $COMPOSER_NAMESPACE.$account / $TASK_QUEUE (callable from $SIGHT_READING_NAMESPACE.$account)"
  fi
  check_backend_key "$key_name" "$SIGHT_READING_NAMESPACE.$account"
  ensure_composer_account "$composer_account" "$composer_key" "$COMPOSER_NAMESPACE.$account" "$composer_secret_file"
}

[ -f "$DESCRIPTION_FILE" ] || { say "Missing the endpoint description: $DESCRIPTION_FILE"; exit 1; }

case ${1:-} in
  dev) shift; setup_dev "$@" ;;
  cloud) shift; setup_cloud "$@" ;;
  -h|--help|"") usage ;;
  *) say "Unknown mode: $1"; usage 1 ;;
esac
