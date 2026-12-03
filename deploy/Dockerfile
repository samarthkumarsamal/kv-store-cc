FROM python:3.11-slim

WORKDIR /app

# Install dependencies before copying source so code changes can reuse this layer.
RUN python -m pip install --no-cache-dir aiohttp==3.14.5 uvloop==0.23.0

COPY kvstore/ ./kvstore/

# Run as a regular user with permission to write the SQLite database.
RUN useradd --system --user-group kv \
    && install -d -o kv -g kv /data

USER kv

ENV KV_HOST=0.0.0.0 \
    PYTHONUNBUFFERED=1

EXPOSE 8080

CMD ["python", "-m", "kvstore.server", "--db", "/data/store.sqlite"]