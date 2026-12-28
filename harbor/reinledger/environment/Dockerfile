# Offline, deterministic ReinLedger benchmark environment.
# Base image pinned by manifest digest (python:3.11-slim-bookworm, multi-arch index digest).
FROM python:3.11-slim-bookworm@sha256:239247b4474bd06f64928957080b8b3f0e6b889288c1d1c9cbe77ad489628254

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    REIN_APP=/app \
    PIP_NO_INDEX=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN groupadd --gid 10001 rein \
    && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin rein

WORKDIR /app
COPY app/ /app/

# Make the helper entry points executable and hand /app to the unprivileged user.
RUN chmod +x /app/tools/selfcheck.py \
    && find /app -name "__pycache__" -type d -prune -exec rm -rf {} + \
    && chown -R 10001:10001 /app \
    && chmod -R a-w /app/legacy /app/seed /app/corda /app/tools

USER 10001:10001

# Harbor verifier mounts tests at /tests and the reference at /solution; working directory is /app.
ENTRYPOINT ["/usr/local/bin/python3"]
CMD ["/app/tools/selfcheck.py"]
