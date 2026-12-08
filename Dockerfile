FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends git ripgrep bubblewrap \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/aifarm
COPY pyproject.toml README.md ./
COPY src ./src
COPY fixtures ./fixtures
RUN pip install --no-cache-dir .

ENV PYTHONUNBUFFERED=1 \
    FARM_FIXTURE_DIR=/opt/aifarm/fixtures/synthetic_service \
    FARM_DATA_DIR=/var/lib/aifarm
EXPOSE 8080
CMD ["python", "-m", "aifarm", "api"]
