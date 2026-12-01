# PROTOTYPE (LAD-339, never merged): a plain container for one agent. No sandbox, no
# LADO_HOME: LADO reaches it only through the Agent API's socket (or TCP port) mounted in.
# Built by prototype/run.sh from the clone's root (prototype/Dockerfile.dockerignore).
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml README.md /opt/lado/
COPY src /opt/lado/src
RUN pip install --no-cache-dir --root-user-action=ignore /opt/lado
COPY prototype /opt/lado/prototype
ENTRYPOINT ["/opt/lado/prototype/entry.sh"]
