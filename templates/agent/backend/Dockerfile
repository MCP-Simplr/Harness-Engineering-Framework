# Built from this folder (backend/) by the mcp-simplr deploy. Listens on $PORT (Cloud Run sets it; 8080 locally).
FROM python:3.12-slim

# uv installs the dependencies listed in pyproject.toml (and uv.lock, when you commit one).
COPY --from=ghcr.io/astral-sh/uv:0.9.7 /uv /bin/uv

WORKDIR /app
COPY pyproject.toml uv.lock* ./
RUN uv sync --no-dev --no-install-project

COPY . .

# Run as a normal user, not root.
RUN useradd --create-home appuser
USER appuser

ENV PORT=8080
#{mcp}
# Trust Cloud Run's front end for X-Forwarded-Proto, so the server names its own address as https://.
ENV FORWARDED_ALLOW_IPS=*
#{/mcp}
CMD exec /app/.venv/bin/uvicorn main:app --host 0.0.0.0 --port "$PORT"
