# syntax=docker/dockerfile:1

# Base image pinned by exact version tag and by digest.
FROM python:3.13.18-slim-trixie@sha256:608ead88b4be5e5f73e861b3fc7cc07076c9565a907051140a252e4d7be36534 AS base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_ROOT_USER_ACTION=ignore
# Pull Debian security fixes published after the base image was built
# (for example the passwd/login.defs fix the platform image scan reports).
RUN apt-get update \
 && apt-get upgrade -y --no-install-recommends \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app

# ---- dependencies: only the requirement list first, so this layer stays cached ----
FROM base AS deps
RUN python -m venv /venv
ENV PATH="/venv/bin:$PATH"
COPY requirements.txt .
RUN pip install -r requirements.txt

# ---- tests run during every build: a failing test means no image ----
FROM deps AS test
COPY requirements-dev.txt .
RUN pip install -r requirements-dev.txt
COPY pytest.ini pyproject.toml wsgi.py gunicorn.conf.py ./
COPY tracker ./tracker
COPY tests ./tests
RUN python -m pytest -q -p no:cacheprovider --cov=tracker --cov-fail-under=80

# ---- final image: runtime, tested code, non-root user ----
FROM base AS runtime
RUN useradd --no-create-home --uid 10001 appuser
COPY --from=deps /venv /venv
# pip is only needed to build the image. Its vendored copies of urllib3,
# msgpack and setuptools are what the platform image scan flags, so the
# running container ships without pip (system copy and venv copy).
RUN /venv/bin/python -m pip uninstall -y -q pip \
 && python -m pip uninstall -y -q pip \
 && rm -rf /usr/local/lib/python3.13/ensurepip
COPY --from=test /app/tracker ./tracker
COPY --from=test /app/wsgi.py /app/gunicorn.conf.py ./
ENV PATH="/venv/bin:$PATH" \
    PORT=8080
USER 10001
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('PORT', '8080') + '/healthz', timeout=2)"]
CMD ["gunicorn", "--config", "gunicorn.conf.py", "wsgi:app"]
