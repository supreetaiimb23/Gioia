#!/bin/sh
# Start TypeDB on loopback, create the study on first boot, then serve the review page.
set -e
DATA="${DATA:-/data}"
STUDY="$DATA/study"
mkdir -p "$DATA/typedb" "$DATA/typedb-logs" "$STUDY/raw" "$DATA/home"
export HOME="$DATA/home"   # Claude Code keeps its settings here

if [ "${GRQ_PROVIDER:-claude}" = "gemini" ]; then
  [ -n "$GEMINI_API_KEY$GOOGLE_API_KEY" ] || echo "warning: GEMINI_API_KEY is not set; uploads and review work, coding runs will fail." >&2
else
  [ -n "$ANTHROPIC_API_KEY" ] || echo "warning: ANTHROPIC_API_KEY is not set; uploads and review work, coding runs will fail." >&2
fi

/opt/typedb/typedb server \
  --server.listen-address 127.0.0.1:1729 \
  --server.http.enabled false \
  --storage.data-directory "$DATA/typedb" \
  --logging.directory "$DATA/typedb-logs" \
  --diagnostics.reporting.metrics false \
  --diagnostics.reporting.errors false \
  --diagnostics.monitoring.enabled false &

python3 - <<'PY'
import socket, sys, time
for _ in range(120):
    try:
        socket.create_connection(("127.0.0.1", 1729), 1).close()
        sys.exit(0)
    except OSError:
        time.sleep(1)
sys.exit("TypeDB did not start within 120 s")
PY

if [ ! -f "$STUDY/study.yaml" ]; then
  cat > "$STUDY/study.yaml" <<YAML
name: ${GRQ_STUDY_NAME:-study}
provider: ${GRQ_PROVIDER:-claude}
model: ${GRQ_MODEL:-opus}
calibration: 1
seed: 1
speakers:
  interviewer: [Me, Interviewer, Q]
  aliases: {}
redact: {}
sources: []
context:
  study_context: ""
research_questions: []
YAML
  echo "created $STUDY/study.yaml"
fi

exec grq -s "$STUDY" review --host 0.0.0.0 --port "${PORT:-10000}"
