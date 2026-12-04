FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HOME=/home/searchlight

WORKDIR /app

RUN addgroup --system searchlight \
    && adduser --system --ingroup searchlight --home /home/searchlight searchlight \
    && mkdir -p /home/searchlight \
    && chown searchlight:searchlight /home/searchlight

COPY pyproject.toml README.md ./
COPY src ./src

RUN python -m pip install --no-cache-dir . \
    && chown -R searchlight:searchlight /app

USER searchlight

# MCP stdio transport: run with `docker run -i --rm searchlight-mcp`.
ENTRYPOINT ["searchlight"]
