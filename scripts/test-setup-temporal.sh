#!/bin/sh
# Tests the Temporal Cloud steps of setup-temporal.sh against a fake `temporal` command, so they can
# be checked without a Cloud account: reading listings across pages, finding the project and API key
# owners, checking the backend's key, and making sure the composer has a service account of its own
# without ever lowering access an account already has.
#
#   scripts/test-setup-temporal.sh        (also run by `make test`)
set -eu

here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
failures=0

# The fake answers from $work/scenario.json and records every command that would change something.
cat > "$work/temporal" <<'FAKE'
#!/usr/bin/env python3
import json, os, sys
work = os.path.dirname(os.path.abspath(__file__))
scenario = json.load(open(os.path.join(work, "scenario.json")))
args = sys.argv[1:]
def arg(name):
    return args[args.index(name) + 1] if name in args else None
def answer(value):
    if value == "FAIL":
        sys.stderr.write("Error: permission denied\n")
        sys.exit(1)
    print(value if isinstance(value, str) else json.dumps(value))
    sys.exit(0)
def record():
    # Like the real CLI, a change asks "(y/yes)?" unless --auto-confirm is given; with its output
    # hidden the script would wait for an answer forever, so here it fails instead.
    if "--auto-confirm" not in args:
        sys.stderr.write("Create (y/yes)? Aborting: --auto-confirm missing\n")
        sys.exit(1)
    with open(os.path.join(work, "changes"), "a") as changes:
        changes.write(" ".join(a for a in args if a not in ("-o", "json", "--auto-confirm")) + "\n")
created = os.path.exists(os.path.join(work, "changes")) and "service-account create" in open(os.path.join(work, "changes")).read()
command = " ".join(args[1:3])
if "echo-args" in args:
    answer(" ".join(args))
if command == "apikey list" and arg("--service-account-id"):
    answer(scenario.get("account_keys", {}).get(arg("--service-account-id"), {"ApiKeys": []}))
if command == "apikey list":
    pages = scenario["api_keys"]
    if pages == "FAIL":
        answer("FAIL")
    page = int(arg("--page-token") or 0)
    answer({"ApiKeys": pages[page], "NextPageToken": str(page + 1) if page + 1 < len(pages) else ""})
if command == "service-account list":
    answer(scenario.get("accounts_after_create" if created else "accounts", {"ServiceAccounts": []}))
if command == "service-account get":
    answer(scenario.get("account", {}).get(arg("--service-account-id"), "FAIL"))
if command == "project list":
    answer(scenario.get("projects", {"Projects": []}))
if command in ("service-account create-namespace-scoped", "service-account update"):
    record()
    sys.exit(0)
if command == "namespace search-attribute":
    if scenario.get("search_attribute") == "FAIL":
        answer("FAIL")
    if scenario.get("search_attribute") == "EXISTS":
        # Some cloud extension versions fail like this even with --idempotent.
        sys.stderr.write("Error: search attribute grade already exists\n")
        sys.exit(1)
    record()
    sys.exit(0)
if command == "namespace get":
    answer(scenario.get("namespace", "FAIL"))
sys.stderr.write("unexpected: temporal " + " ".join(args) + "\n")
sys.exit(1)
FAKE
chmod +x "$work/temporal"

# Runs one of the script's functions with the fake on the PATH; sets $out, $status and $changes.
run() { # <scenario JSON> <function and arguments...>
  printf '%s' "$1" > "$work/scenario.json"
  shift
  : > "$work/changes"
  cat > "$work/run.sh" <<RUN
set -eu
say() { printf '%s\n' "\$*"; }
# Every function in the script, and the Python helpers they share; the script's own commands don't run.
eval "\$(awk '/^JSON_HELPERS=/,/^'"'"'\$/; /^GRADE_SEARCH_ATTRIBUTE=/; /^[a-z_]+\(\) \{/,/^}/' "$here/setup-temporal.sh")"
# Saves the key in a file (its second argument) the way a paste would arrive: on standard input.
save_key_from() { save_api_key "\$1" < "\$2"; }
"\$@"
RUN
  status=0
  out=$(PATH="$work:$PATH" sh "$work/run.sh" "$@" 2>&1) || status=$?
  changes=$(cat "$work/changes")
}

check() { # <name> <expected status> <text the output must contain> <expected change, or "">
  name=$1
  ok=true
  [ "$status" = "$2" ] || ok=false
  case $out in *"$3"*) ;; *) ok=false ;; esac
  case $4 in
    "") [ -z "$changes" ] || ok=false ;;
    *) case $changes in *"$4"*) ;; *) ok=false ;; esac ;;
  esac
  if $ok; then
    echo "ok:   $name"
  else
    failures=$((failures + 1))
    printf 'FAIL: %s\n  status %s (expected %s)\n  output: %s\n  changes: [%s] (expected [%s])\n' \
      "$name" "$status" "$2" "$out" "$changes" "$4"
  fi
}

NS=music-composer.a2dd6
BACKEND_NS=music-sight-reading.a2dd6
backend_key() { printf '{"id":"k-b","spec":{"displayName":"music-sight-reading-api-key","ownerType":"OWNER_TYPE_SERVICE_ACCOUNT","ownerId":"%s"}}' "$1"; }
filler='{"id":"k-x","spec":{"displayName":"someone-else","ownerType":"OWNER_TYPE_USER","ownerId":"u-1"}}'
composer_accounts='{"ServiceAccounts":[{"id":"sa-c","spec":{"name":"music-composer-service-account"}}]}'
composer_key='{"ApiKeys":[{"id":"k-c","spec":{"displayName":"music-composer-api-key"}}]}'

# ----- listings across pages, and the backend's key -----

scoped_backend='{"spec":{"namespaceScopedAccess":{"namespace":"'$BACKEND_NS'","access":{"permission":"PERMISSION_WRITE"}}}}'
run '{"api_keys":[['"$filler"'],['"$filler"'],['"$(backend_key sa-b)"']],"account":{"sa-b":'"$scoped_backend"'}}' \
  check_backend_key music-sight-reading-api-key "$BACKEND_NS"
check "backend key on page 3 of the listing is found and can write" 0 "can use $BACKEND_NS (scoped $BACKEND_NS write)" ""

run '{"api_keys":[['"$(backend_key sa-b)"']],"account":{"sa-b":{"spec":{"namespaceScopedAccess":{"namespace":"'$BACKEND_NS'","access":{"permission":"PERMISSION_READ"}}}}}}' \
  check_backend_key music-sight-reading-api-key "$BACKEND_NS"
check "backend key that can only read: warned, nothing changed" 0 "warning:" ""

run '{"api_keys":"FAIL"}' check_backend_key music-sight-reading-api-key "$BACKEND_NS"
check "API keys unreadable: says so" 1 "Couldn't read the API keys" ""

run '{"api_keys":[['"$filler"']]}' check_backend_key music-sight-reading-api-key "$BACKEND_NS"
check "backend key missing: warned" 0 "warning: no Temporal Cloud API key called" ""

run '{"api_keys":[[{"id":"k-b","spec":{"displayName":"music-sight-reading-api-key","owner":{}}}]]}' api_key_owner music-sight-reading-api-key
check "owner can't be told: reported as unknown" 0 "unknown" ""

# ----- the composer's own service account -----

ensure() { run "$1" ensure_composer_account music-composer-service-account music-composer-api-key "$NS" "${2:-}"; }

ensure '{"accounts":{"ServiceAccounts":[]},"accounts_after_create":'"$composer_accounts"',"account_keys":{"sa-c":'"$composer_key"'}}'
check "no composer account: created with write on its namespace only" 0 "created: service account" \
  "service-account create-namespace-scoped --name music-composer-service-account --namespace $NS --namespace-permission write"

ensure '{"accounts":'"$composer_accounts"',"account":{"sa-c":{"spec":{"access":{"namespaceAccesses":{"'$NS'":{"permission":"write"}}}}}},"account_keys":{"sa-c":'"$composer_key"'}}'
check "composer account with write and its key: nothing changed" 0 "exists:  API key music-composer-api-key" ""

ensure '{"accounts":'"$composer_accounts"',"account":{"sa-c":{"spec":{"access":{"namespaceAccesses":[{"namespace":"'$NS'","permission":"PERMISSION_ADMIN"}]}}}},"account_keys":{"sa-c":'"$composer_key"'}}'
check "composer account with admin, as a list: never lowered" 0 "(admin)" ""

ensure '{"accounts":'"$composer_accounts"',"account":{"sa-c":{"spec":{"access":{"accountAccess":{"role":"finance-admin"}}}}},"account_keys":{"sa-c":'"$composer_key"'}}'
check "finance-admin is not namespace access: write granted" 0 "granted:" \
  "service-account update --service-account-id sa-c --namespace-access $NS=write"

ensure '{"accounts":'"$composer_accounts"',"account":{"sa-c":{"spec":{"namespaceScopedAccess":{"namespace":"'$NS'","access":{"permission":"PERMISSION_READ"}}}}},"account_keys":{"sa-c":'"$composer_key"'}}'
check "limited to the composer's namespace with read: raised to write" 0 "(had: read)" \
  "service-account update --service-account-id sa-c --namespace-permission write"

ensure '{"accounts":'"$composer_accounts"',"account":{"sa-c":'"$scoped_backend"'}}'
check "limited to another namespace: stops" 1 "limited to another namespace" ""

ensure '{"accounts":'"$composer_accounts"',"account":{"sa-c":"FAIL"}}'
check "composer account unreadable: stops without changing" 1 "Couldn't read service account sa-c" ""

ensure '{"accounts":'"$composer_accounts"',"account":{"sa-c":"not json"}}'
check "composer account not JSON: stops without changing" 1 "not JSON" ""

ensure '{"accounts":'"$composer_accounts"',"account":{"sa-c":{"spec":{"access":{"namespaceAccesses":{"'$NS'":{"permission":"write"}}}}}}}'
check "composer key missing: explains how to create it" 0 "create an API key
named music-composer-api-key" ""

# ----- saving the composer's key in its Secret's env file -----

secret="$work/composer-temporal-secret.env"
printf '# comment kept\n#TEMPORAL_API_KEY=\n' > "$secret"
chmod 644 "$secret"
printf 'sk-new-key\n' > "$work/key"
run '{}' save_key_from "$secret" "$work/key"
perms=$(ls -l "$secret" | cut -c1-10)
content=$(cat "$secret")
status_was=$status
out="$content|$perms"; status=$status_was
check "key saved into the empty template, comments kept, only you can read it" 0 \
  "# comment kept
#TEMPORAL_API_KEY=
TEMPORAL_API_KEY=sk-new-key|-rw-------" ""

printf 'sk-replacement\n' > "$work/key"
run '{}' save_key_from "$secret" "$work/key"
out="$(grep -c '^TEMPORAL_API_KEY=' "$secret") $(grep '^TEMPORAL_API_KEY=' "$secret")"
check "saving again replaces the key rather than adding a second" 0 "1 TEMPORAL_API_KEY=sk-replacement" ""

run '{}' ask_for_composer_key "$secret" music-composer-api-key
check "key already saved: not asked for again" 0 "saved:   the composer's API key is in" ""
case $out in *sk-replacement*) failures=$((failures + 1)); echo "FAIL: the saved key was printed" ;; *) echo "ok:   the saved key is never printed" ;; esac

printf '#TEMPORAL_API_KEY=\n' > "$secret"
run '{}' ask_for_composer_key "$secret" music-composer-api-key
check "no key and no terminal: says where to put it, doesn't ask" 0 "Then save it in $secret" ""

ensure '{"accounts":'"$composer_accounts"',"account":{"sa-c":{"spec":{"access":{"namespaceAccesses":{"'$NS'":{"permission":"write"}}}}}}}'
check "key missing in Cloud: no secret file given, explains the UI steps" 0 "create an API key" ""

# ----- the composer's grade search attribute -----

run '{}' ensure_grade_search_attribute "$NS"
check "grade search attribute: created as an Int, a repeat left alone" 0 "ready:   search attribute grade (Int) in $NS" \
  "namespace search-attribute create --namespace $NS --name grade --type Int --idempotent"

run '{"search_attribute":"FAIL"}' ensure_grade_search_attribute "$NS"
check "grade search attribute can't be added: stops" 1 "Couldn't add the search attribute grade" ""

run '{"search_attribute":"EXISTS","namespace":{"namespace":{"spec":{"customSearchAttributes":{"grade":"SEARCH_ATTRIBUTE_TYPE_INT"}}}}}' \
  ensure_grade_search_attribute "$NS"
check "grade search attribute: 'already exists' despite --idempotent, as an Int: carries on" 0 \
  "exists:  search attribute grade (Int) in $NS" ""

run '{"search_attribute":"EXISTS","namespace":{"namespace":{"spec":{"customSearchAttributes":{"grade":"SEARCH_ATTRIBUTE_TYPE_KEYWORD"}}}}}' \
  ensure_grade_search_attribute "$NS"
check "grade search attribute: exists as another type: stops with the CLI's error" 1 "already exists" ""

# ----- which calls read the CLI's config file -----

run '{}' temporal_cli operator echo-args --address localhost:7233
check "dev calls skip the config file, so a Cloud login there can't turn on TLS" 0 "--disable-config-file" ""

run '{}' temporal_cli cloud echo-args
case $out in
  *--disable-config-file*) failures=$((failures + 1)); echo "FAIL: cloud calls read the config file (their login): $out" ;;
  *--command-timeout*) echo "ok:   cloud calls read the config file (their login) and get a timeout" ;;
  *) failures=$((failures + 1)); echo "FAIL: cloud calls get a timeout: $out" ;;
esac

# ----- projects -----

projects='{"Projects":[{"id":"p-111","spec":{"displayName":"default"}},{"id":"p-222","spec":{"displayName":"donald"}}]}'
run '{"projects":'"$projects"'}' project_id donald; check "project found by name" 0 "p-222" ""
run '{"projects":'"$projects"'}' project_id p-222; check "project found by ID" 0 "p-222" ""
run '{"projects":"FAIL"}' project_id donald; check "projects unreadable: says so" 1 "Couldn't read the projects" ""

if [ "$failures" -gt 0 ]; then
  echo "$failures failed"
  exit 1
fi
echo "all passed"
