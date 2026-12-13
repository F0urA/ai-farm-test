FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends git ripgrep bubblewrap \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/aifarm
# Dependencies are installed from a stub package first. A later change to the
# application source then reuses this layer instead of downloading litellm again.
COPY pyproject.toml README.md ./
COPY src/aifarm/__init__.py src/aifarm/__init__.py
RUN --mount=type=cache,target=/root/.cache/pip pip install .
COPY src ./src
COPY fixtures ./fixtures
RUN pip install --no-deps --no-cache-dir .

ENV PYTHONUNBUFFERED=1 \
    FARM_FIXTURE_DIR=/opt/aifarm/fixtures/synthetic_service \
    FARM_DATA_DIR=/var/lib/aifarm
EXPOSE 8080
CMD ["python", "-m", "aifarm", "api"]
