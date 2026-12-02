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
#   scripts/setup-temporal.sh cloud --account <account id> [--region <region>] [--auth-method api_key|mtls]
#       Temporal Cloud, with tcld (sign in first with `tcld login`). --region and --auth-method
#       are only needed when a namespace has to be created.
#
# Names can be changed with SIGHT_READING_NAMESPACE, COMPOSER_NAMESPACE, COMPOSER_NEXUS_ENDPOINT,
# COMPOSER_TASK_QUEUE and RETENTION_DAYS (default 30).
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

setup_cloud() {
  account="" region="" auth_method=api_key
  while [ $# -gt 0 ]; do
    case $1 in
      --account) account=$2; shift 2 ;;
      --region) region=$2; shift 2 ;;
      --auth-method) auth_method=$2; shift 2 ;;
      -h|--help) usage ;;
      *) say "Unknown option: $1"; usage 1 ;;
    esac
  done
  [ -n "$account" ] || { say "--account is required (the suffix of your namespaces, e.g. a2dd6)"; exit 1; }
  command -v tcld >/dev/null || { say "tcld is needed: https://docs.temporal.io/cloud/tcld"; exit 1; }

  for name in "$SIGHT_READING_NAMESPACE" "$COMPOSER_NAMESPACE"; do
    if tcld namespace get --namespace "$name.$account" >/dev/null 2>&1; then
      say "exists:  namespace $name.$account"
      continue
    fi
    [ -n "$region" ] || { say "Namespace $name.$account doesn't exist: rerun with --region (see tcld account list-regions)"; exit 1; }
    tcld namespace create --namespace "$name" --region "$region" --retention-days "$RETENTION_DAYS" \
      --auth-method "$auth_method" >/dev/null
    # Creating a namespace is asynchronous; it can take a minute or two to become active.
    say "created: namespace $name.$account (check it is active with: tcld namespace get -n $name.$account)"
  done

  if tcld nexus endpoint get --name "$ENDPOINT" >/dev/null 2>&1; then
    say "exists:  Nexus endpoint $ENDPOINT"
    tcld nexus endpoint update --name "$ENDPOINT" --description-file "$DESCRIPTION_FILE" >/dev/null
    say "updated: Nexus endpoint $ENDPOINT description"
    tcld nexus endpoint allowed-namespace add --name "$ENDPOINT" --namespace "$SIGHT_READING_NAMESPACE.$account" >/dev/null 2>&1 \
      && say "allowed: $SIGHT_READING_NAMESPACE.$account may call $ENDPOINT" || true
  else
    tcld nexus endpoint create --name "$ENDPOINT" \
      --target-namespace "$COMPOSER_NAMESPACE.$account" --target-task-queue "$TASK_QUEUE" \
      --allow-namespace "$SIGHT_READING_NAMESPACE.$account" --description-file "$DESCRIPTION_FILE" >/dev/null
    say "created: Nexus endpoint $ENDPOINT -> $COMPOSER_NAMESPACE.$account / $TASK_QUEUE (callable from $SIGHT_READING_NAMESPACE.$account)"
  fi
  say "The composer's API key (or client certificate) must also be allowed to use $COMPOSER_NAMESPACE.$account."
}

[ -f "$DESCRIPTION_FILE" ] || { say "Missing the endpoint description: $DESCRIPTION_FILE"; exit 1; }

case ${1:-} in
  dev) shift; setup_dev "$@" ;;
  cloud) shift; setup_cloud "$@" ;;
  -h|--help|"") usage ;;
  *) say "Unknown mode: $1"; usage 1 ;;
esac
