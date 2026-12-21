#!/bin/sh
set -eu
cd "$(dirname "$0")"
# Finder can launch Terminal with a shorter PATH than an interactive shell.
export PATH="$PATH:/usr/local/bin:/opt/homebrew/bin:/Applications/Docker.app/Contents/Resources/bin"
# Record only fixed progress labels and exit codes, never interactive input or command output.
umask 077
export SV_LAUNCH_LOG="$PWD/startup.log"
: > "$SV_LAUNCH_LOG"
record() { printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$1" >> "$SV_LAUNCH_LOG"; }
record 'Launcher started'
finish() {
    result=$?
    record "Launcher exit $result"
    if [ "$result" -ne 0 ]; then
        printf '\nLaunch stopped (exit %s). See the message above.\n' "$result" >&2
        if [ -t 0 ]; then
            printf 'Press Return to close this window. '
            read -r answer || true
        fi
    fi
}
trap finish EXIT
./scripts/start.sh
record "Verifying application and worker queues"
./scripts/verify.sh
record "Verification passed. Opening site"
open "http://$(docker compose port web 80)/"
