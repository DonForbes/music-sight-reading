#!/bin/sh
# Create the Temporal namespaces and the Nexus endpoint the app needs, when they don't exist yet.
# Safe to run again: anything that already exists is left as it is.
#
#   music-sight-reading   the backend: one UserWorkflow per user
#   music-composer        the composer: one PieceWorkflow per piece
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
#                                   [--api-key-name <name>]
#                                   [--auth-method api_key|mtls [--ca-certificate-file <pem>]]
#       Temporal Cloud, with the Temporal CLI's cloud extension (`brew install temporalio/brew/temporal-cloud`,
#       then sign in with `temporal cloud login`). New namespaces and the endpoint go in the project
#       (TEMPORAL_PROJECT, default "default": the account's default project). --region, and for mTLS
#       --ca-certificate-file, are only needed when a namespace has to be created. The owner of the
#       API key named by --api-key-name (TEMPORAL_API_KEY_NAME), which the apps connect with, is given
#       write access to the composer's namespace too.
#
# Names can be changed with SIGHT_READING_NAMESPACE, COMPOSER_NAMESPACE, COMPOSER_NEXUS_ENDPOINT,
# COMPOSER_TASK_QUEUE, RETENTION_DAYS (default 30) and, on Temporal Cloud, TEMPORAL_PROJECT and
# TEMPORAL_API_KEY_NAME.
set -eu

SIGHT_READING_NAMESPACE=${SIGHT_READING_NAMESPACE:-music-sight-reading}
COMPOSER_NAMESPACE=${COMPOSER_NAMESPACE:-music-composer}
ENDPOINT=${COMPOSER_NEXUS_ENDPOINT:-music-composer}
TASK_QUEUE=${COMPOSER_TASK_QUEUE:-music-composer}
RETENTION_DAYS=${RETENTION_DAYS:-30}
# The endpoint's description, shown in the Temporal UI: the full API of the composer's Nexus service.
# It lives with the composer's code; the Compose setup container mounts it at the same relative path.
DESCRIPTION_FILE=${COMPOSER_ENDPOINT_DESCRIPTION:-$(dirname "$0")/../composer/nexus-endpoint.md}

usage() {
  # The comment block at the top of this file, whatever its length.
  sed -n '2,/^set -eu$/{/^#/p;}' "$0" | sed 's/^# \{0,1\}//'
  exit "${1:-0}"
}

say() { printf '%s\n' "$*"; }

setup_dev() {
  address=${TEMPORAL_ADDRESS:-localhost:7233}
  while [ $# -gt 0 ]; do
    case $1 in
      --address) address=$2; shift 2 ;;
      -h|--help) usage ;;
      *) say "Unknown option: $1"; usage 1 ;;
    esac
  done
  command -v temporal >/dev/null || { say "The temporal CLI is needed: https://docs.temporal.io/cli"; exit 1; }

  for namespace in "$SIGHT_READING_NAMESPACE" "$COMPOSER_NAMESPACE"; do
    if temporal operator namespace describe --address "$address" --namespace "$namespace" >/dev/null 2>&1; then
      say "exists:  namespace $namespace"
    else
      temporal operator namespace create --address "$address" --namespace "$namespace" --retention "${RETENTION_DAYS}d" >/dev/null
      say "created: namespace $namespace"
    fi
  done

  # A dev server or self-hosted cluster has no per-endpoint caller allow list.
  if temporal operator nexus endpoint get --address "$address" --name "$ENDPOINT" >/dev/null 2>&1; then
    say "exists:  Nexus endpoint $ENDPOINT"
    temporal operator nexus endpoint update --address "$address" --name "$ENDPOINT" \
      --description-file "$DESCRIPTION_FILE" >/dev/null
    say "updated: Nexus endpoint $ENDPOINT description"
  else
    temporal operator nexus endpoint create --address "$address" --name "$ENDPOINT" \
      --target-namespace "$COMPOSER_NAMESPACE" --target-task-queue "$TASK_QUEUE" \
      --description-file "$DESCRIPTION_FILE" >/dev/null
    say "created: Nexus endpoint $ENDPOINT -> $COMPOSER_NAMESPACE / $TASK_QUEUE"
  fi
}

# The ID of the Temporal Cloud project with this name (or ID), or nothing for the default project.
project_id() {
  case $1 in
    ""|default) return 0 ;;
  esac
  temporal cloud project list -o json | python3 -c '
import json, sys
wanted = sys.argv[1]
def projects(node):
    """Every object in the listing that has an id, wherever the listing nests them."""
    if isinstance(node, dict):
        if any(k in node for k in ("id", "projectId", "project_id")):
            yield node
        for value in node.values():
            yield from projects(value)
    elif isinstance(node, list):
        for value in node:
            yield from projects(value)
def names(node):
    found = [node.get(k) for k in ("id", "projectId", "project_id", "name", "displayName", "display_name")]
    spec = node.get("spec") if isinstance(node.get("spec"), dict) else {}
    found += [spec.get(k) for k in ("name", "displayName", "display_name")]
    return {str(n) for n in found if n}
for project in projects(json.load(sys.stdin)):
    if wanted in names(project):
        print(project.get("id") or project.get("projectId") or project.get("project_id"))
        break
' "$1"
}

# "<owner type> <owner id>" of the Temporal Cloud API key with this display name (or ID), if any.
api_key_owner() {
  temporal cloud apikey list -o json | python3 -c '
import json, sys
wanted = sys.argv[1]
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
for key in objects(json.load(sys.stdin)):
    if wanted in (field(key, "displayName", "display_name", "name"), field(key, "id", "keyId", "key_id")):
        owner_type = field(key, "ownerType", "owner_type").lower().replace("_", "-")
        kind = "service-account" if "service" in owner_type else "user" if "user" in owner_type else owner_type
        print(kind or "unknown", field(key, "ownerId", "owner_id"))
        break
' "$1"
}

# How a service account can reach a namespace: "yes" (it already has write or admin, or an account
# role that covers every namespace), "scoped" (it is limited to one namespace), or "no".
service_account_access() {
  temporal cloud service-account get --service-account-id "$1" -o json | python3 -c '
import json, sys
namespace = sys.argv[1]
account = json.load(sys.stdin)
def objects(node):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from objects(value)
    elif isinstance(node, list):
        for value in node:
            yield from objects(value)
for node in objects(account):
    if any(k in node for k in ("namespaceScopedAccess", "namespace_scoped_access")):
        print("scoped"); raise SystemExit
    for key in ("accountAccess", "account_access"):
        role = str((node.get(key) or {}).get("role", "")).lower() if isinstance(node.get(key), dict) else ""
        if any(r in role for r in ("owner", "admin")):
            print("yes"); raise SystemExit
    for key in ("namespaceAccesses", "namespace_accesses"):
        access = node.get(key)
        if isinstance(access, dict) and namespace in access:
            permission = json.dumps(access[namespace]).lower()
            if "write" in permission or "admin" in permission:
                print("yes"); raise SystemExit
print("no")
' "$2"
}

# Gives the owner of the apps' API key write access to the composer's namespace, so the composer
# worker can connect with the same key as the backend.
grant_key_access() {
  key_name=$1 namespace=$2
  [ -n "$key_name" ] || { say "skipped: no API key name, so no access granted to $namespace"; return 0; }
  set -- $(api_key_owner "$key_name")
  owner_type=${1:-} owner_id=${2:-}
  case $owner_type in
    "") say "No Temporal Cloud API key called $key_name (see: temporal cloud apikey list)"; exit 1 ;;
    service-account)
      case $(service_account_access "$owner_id" "$namespace") in
        yes) say "access:  API key $key_name (service account $owner_id) can already use $namespace" ;;
        scoped)
          say "API key $key_name belongs to service account $owner_id, which is limited to one namespace and"
          say "can't be given $namespace: use an account- or project-scoped service account's key instead."
          exit 1 ;;
        *)
          temporal cloud service-account update --service-account-id "$owner_id" \
            --namespace-access "$namespace=write" --idempotent >/dev/null
          say "granted: API key $key_name (service account $owner_id) write access to $namespace" ;;
      esac ;;
    *)
      # Changing a user's access means re-applying their whole definition: left to a person.
      say "API key $key_name belongs to a user ($owner_id). Give that user write access to $namespace"
      say "in the Temporal Cloud UI, or with: temporal cloud user edit --user-id $owner_id" ;;
  esac
}

setup_cloud() {
  account="" project=${TEMPORAL_PROJECT:-default} region="" auth_method=api_key ca_file=""
  key_name=${TEMPORAL_API_KEY_NAME:-}
  while [ $# -gt 0 ]; do
    case $1 in
      --account) account=$2; shift 2 ;;
      --project) project=$2; shift 2 ;;
      --api-key-name) key_name=$2; shift 2 ;;
      --region) region=$2; shift 2 ;;
      --auth-method) auth_method=$2; shift 2 ;;
      --ca-certificate-file) ca_file=$2; shift 2 ;;
      -h|--help) usage ;;
      *) say "Unknown option: $1"; usage 1 ;;
    esac
  done
  [ -n "$account" ] || { say "--account is required (the suffix of your namespaces, e.g. a2dd6)"; exit 1; }
  command -v temporal >/dev/null && temporal cloud whoami >/dev/null 2>&1 || {
    say "The Temporal CLI's cloud extension is needed, signed in:"
    say "  brew install temporalio/brew/temporal-cloud && temporal cloud login"
    exit 1
  }

  # New namespaces and the endpoint are created in the project; "default" is the account's default.
  set --
  if [ "$project" != default ] && [ -n "$project" ]; then
    id=$(project_id "$project")
    [ -n "$id" ] || { say "No Temporal Cloud project called $project (see: temporal cloud project list)"; exit 1; }
    set -- --project-id "$id"
    say "project: $project ($id)"
  else
    say "project: the account's default project"
  fi

  for name in "$SIGHT_READING_NAMESPACE" "$COMPOSER_NAMESPACE"; do
    if temporal cloud namespace get --namespace "$name.$account" >/dev/null 2>&1; then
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
    temporal cloud namespace create --name "$name" --region "$region" --retention-days "$RETENTION_DAYS" \
      $auth --idempotent "$@" >/dev/null
    say "created: namespace $name.$account"
  done

  if temporal cloud nexus endpoint get --name "$ENDPOINT" >/dev/null 2>&1; then
    say "exists:  Nexus endpoint $ENDPOINT"
    temporal cloud nexus endpoint update --name "$ENDPOINT" --description-file "$DESCRIPTION_FILE" >/dev/null
    say "updated: Nexus endpoint $ENDPOINT description"
    temporal cloud nexus endpoint allowed-namespace add --name "$ENDPOINT" \
      --namespace "$SIGHT_READING_NAMESPACE.$account" --idempotent >/dev/null
    say "allowed: $SIGHT_READING_NAMESPACE.$account may call $ENDPOINT"
  else
    temporal cloud nexus endpoint create --name "$ENDPOINT" \
      --target-namespace "$COMPOSER_NAMESPACE.$account" --target-task-queue "$TASK_QUEUE" \
      --allow-namespace "$SIGHT_READING_NAMESPACE.$account" --description-file "$DESCRIPTION_FILE" --idempotent "$@" >/dev/null
    say "created: Nexus endpoint $ENDPOINT -> $COMPOSER_NAMESPACE.$account / $TASK_QUEUE (callable from $SIGHT_READING_NAMESPACE.$account)"
  fi
  grant_key_access "$key_name" "$COMPOSER_NAMESPACE.$account"
}

[ -f "$DESCRIPTION_FILE" ] || { say "Missing the endpoint description: $DESCRIPTION_FILE"; exit 1; }

case ${1:-} in
  dev) shift; setup_dev "$@" ;;
  cloud) shift; setup_cloud "$@" ;;
  -h|--help|"") usage ;;
  *) say "Unknown mode: $1"; usage 1 ;;
esac
