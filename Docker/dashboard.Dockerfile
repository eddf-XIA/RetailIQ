# syntax=docker/dockerfile:1.7
# RetailIQ dashboard image (Streamlit). No JVM: Gold Delta tables are read with delta-rs.
# Runs locally (Docker Compose) and on Cloud Run, which injects $PORT.
#
#   docker build -f Docker/dashboard.Dockerfile -t retailiq-dashboard .

FROM python:3.13.13-slim-trixie@sha256:aa938a849bcb82dce8f49480f056ab82bf5c1c3ebc294f0430f37b6820e7f286

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PORT=8080 \
    RETAILIQ_LAKEHOUSE_ROOT=/data/lakehouse

WORKDIR /app
COPY requirements/dashboard.txt requirements/dashboard.txt
RUN pip install -r requirements/dashboard.txt

COPY BI BI
COPY .streamlit/config.toml .streamlit/config.toml

RUN useradd --uid 10001 --create-home --shell /usr/sbin/nologin retailiq
USER 10001

EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen(f\"http://127.0.0.1:{os.environ.get('PORT', '8080')}/_stcore/health\", timeout=4)"]

# Bind to all interfaces inside the container; the host port mapping restricts exposure.
CMD ["sh", "-c", "exec streamlit run BI/app.py --server.address=0.0.0.0 --server.port=${PORT}"]
