#!/bin/sh
# TypeDB for GOS: loopback only, no telemetry, data kept next to the studies.
cd "$(dirname "$0")/.." || exit 1
mkdir -p typedb-data typedb-logs
exec /opt/homebrew/opt/typedb/bin/typedb --config /opt/homebrew/etc/typedb/config.yml \
  --server.listen-address 127.0.0.1:1729 --server.http.enabled false \
  --storage.data-directory "$PWD/typedb-data" --logging.directory "$PWD/typedb-logs" \
  --diagnostics.reporting.metrics false --diagnostics.reporting.errors false --diagnostics.monitoring.enabled false
