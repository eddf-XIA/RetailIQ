# syntax=docker/dockerfile:1.7
# RetailIQ pipeline image: ingestion, profiling, PostgreSQL load, Spark + Delta Lakehouse,
# forecasting and independent verification. Build context = repository root.
#
#   docker build -f Docker/pipeline.Dockerfile -t retailiq-pipeline .

# Java 21 runtime from the Eclipse Temurin image (pinned by digest).
FROM eclipse-temurin:21-jre-noble@sha256:d8c4be3c3bfbb003cf84ce7ad32dd73533cee8f21bd8a0a1f9a38eaddcdfd443 AS jre

FROM python:3.13.13-slim-trixie@sha256:aa938a849bcb82dce8f49480f056ab82bf5c1c3ebc294f0430f37b6820e7f286

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    JAVA_HOME=/opt/java/openjdk \
    PATH=/opt/java/openjdk/bin:$PATH \
    PYTHONPATH=/app/Scripts:/app/BI \
    MPLCONFIGDIR=/tmp/matplotlib \
    RETAILIQ_SPARK_JARS_DIR=/opt/retailiq/jars \
    RETAILIQ_DATA_ROOT=/data \
    RETAILIQ_REPORTS_DIR=/reports \
    RETAILIQ_SPARK_DRIVER_MEMORY=4g

COPY --from=jre /opt/java/openjdk /opt/java/openjdk

# procps provides `ps`, which Spark's launcher scripts call.
RUN apt-get update \
    && apt-get install -y --no-install-recommends procps \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements/pipeline.txt requirements/pipeline.txt
RUN pip install -r requirements/pipeline.txt

# Delta Lake jars resolved at build time with SHA-1 verification (no runtime downloads).
COPY Scripts/tools/fetch_jars.py Scripts/tools/fetch_jars.py
RUN python Scripts/tools/fetch_jars.py /opt/retailiq/jars

COPY pyproject.toml ./
COPY Scripts/retailiq Scripts/retailiq
COPY Scripts/sql Scripts/sql
COPY Scripts/verification Scripts/verification
COPY BI/retailiq_bi BI/retailiq_bi

RUN useradd --uid 10001 --create-home --shell /usr/sbin/nologin retailiq \
    && mkdir -p /data /reports /tmp/matplotlib \
    && chown -R retailiq:retailiq /data /reports /tmp/matplotlib
USER 10001

ENTRYPOINT ["python", "-m", "retailiq.pipeline"]
CMD ["run"]
