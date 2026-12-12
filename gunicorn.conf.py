"""gunicorn settings. Everything that changes between environments comes from environment variables."""
import os

bind = f"0.0.0.0:{os.environ.get('PORT', '8080')}"
workers = int(os.environ.get("WEB_CONCURRENCY", "2"))
threads = 4                # a slow request cannot block the health checks
timeout = 30
graceful_timeout = 20      # on SIGTERM, finish running requests for up to 20 s, then stop
accesslog = "-"
errorlog = "-"
control_socket_disable = True  # no admin socket: the container is read-only and nothing uses it
