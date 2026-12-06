# Reproducible image for the Autonomous Portfolio Management System.
# Base image pinned to an exact Python patch release; all Python packages are
# pinned to exact versions in requirements.lock (installed with --no-deps).
FROM python:3.13.1-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONPATH=/app/src

WORKDIR /app

# Dependencies first so this layer is cached when only source changes.
COPY requirements.lock ./
RUN pip install --no-deps -r requirements.lock

COPY pyproject.toml README.md SUBMISSION.md ./
COPY config ./config
COPY data ./data
COPY src ./src
COPY tests ./tests
COPY benchmarks ./benchmarks

# Default: simulate 50 clients over 2 years on the sample evaluation book, then
# independently replay the audit log and report breaches. (~10 s)
CMD ["python", "-m", "apms", "run", "--clients-file", "data/sample/clients.json", "--verify"]
