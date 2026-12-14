# Stage 1: compile the engine and C++ bots.
FROM debian:bookworm-slim AS engine
RUN apt-get update \
    && apt-get install -y --no-install-recommends g++ cmake make git ca-certificates \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /src
COPY CMakeLists.txt ./
COPY engine ./engine
COPY bots ./bots
RUN cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DFROSTLINE_BUILD_TESTS=OFF \
    && cmake --build build --parallel

# Stage 2: the Python server, with the compiled binaries copied in.
FROM python:3.15-slim-bookworm
RUN apt-get update \
    && apt-get install -y --no-install-recommends libstdc++6 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home arena

WORKDIR /app
COPY server/pyproject.toml server/README.md server/
COPY server/arena server/arena
RUN pip install --no-cache-dir ./server

COPY bots bots
COPY maps maps
COPY assets assets
COPY web web
COPY protocol protocol
COPY --from=engine /src/build/bin build/bin

ENV FROSTLINE_ROOT=/app \
    FROSTLINE_DATA_DIR=/data \
    FROSTLINE_UPLOAD_DIR=/data/uploads \
    PYTHONUNBUFFERED=1
RUN mkdir -p /data && chown arena:arena /data
VOLUME /data
USER arena

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:' + __import__('os').environ.get('PORT', '8000') + '/api/health')"
CMD ["sh", "-c", "uvicorn --factory arena.app:create_app --host 0.0.0.0 --port ${PORT:-8000}"]
