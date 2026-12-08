#!/bin/sh
set -e
mkdir -p /app/output/runs
chown appuser:appuser /app/output /app/output/runs
exec su appuser -s /bin/sh -c 'exec "$0" "$@"' -- "$@"
