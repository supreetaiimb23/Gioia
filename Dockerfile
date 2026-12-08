# Gioia Coding on one container: TypeDB (the graph GOS uses), Claude Code (the coding agents) and the review page.
# Data (study, uploads, database) lives on the disk mounted at /data.

FROM typedb/typedb:3.15.0 AS typedb

FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive LANG=C.UTF-8 LC_ALL=C.UTF-8 PYTHONUNBUFFERED=1
RUN apt-get update \
 && apt-get install -y --no-install-recommends python3 python3-venv python3-pip git nodejs npm pandoc librsvg2-bin \
    ca-certificates tini \
 && rm -rf /var/lib/apt/lists/*
RUN npm install -g @anthropic-ai/claude-code && npm cache clean --force

COPY --from=typedb /opt/typedb-server-linux-x86_64 /opt/typedb

WORKDIR /app
COPY gioia-on-steroids ./gioia-on-steroids
COPY gioia-rq ./gioia-rq
RUN python3 -m venv /opt/venv \
 && if [ -f gioia-on-steroids/pyproject.toml ]; then /opt/venv/bin/pip install --no-cache-dir ./gioia-on-steroids; \
    else /opt/venv/bin/pip install --no-cache-dir \
      "git+https://github.com/Samuli1337/gioia-on-steroids@012425c6a972d0f63a7675915baefec3f7e7fbb8"; fi \
 && /opt/venv/bin/pip install --no-cache-dir ./gioia-rq
COPY deploy/start.sh /app/start.sh
RUN chmod +x /app/start.sh

ENV PATH=/opt/venv/bin:$PATH DATA=/data PORT=10000
EXPOSE 10000
ENTRYPOINT ["tini", "--"]
CMD ["/app/start.sh"]
