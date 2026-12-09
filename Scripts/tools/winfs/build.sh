#!/usr/bin/env bash
# Builds retailiq-winfs.jar (Windows development hosts only) against the Hadoop client
# jars bundled with the installed PySpark distribution. Requires a JDK (javac, jar).
set -euo pipefail
cd "$(dirname "$0")"
SPARK_JARS="$(python -c 'import os, pyspark; print(os.path.join(os.path.dirname(pyspark.__file__), "jars"))')"
SEP=":"; case "$(uname -s)" in MINGW*|MSYS*|CYGWIN*) SEP=";";; esac
rm -rf build && mkdir -p build
javac -proc:none --release 17 -cp "${SPARK_JARS}/*${SEP}." -d build src/edu/uchicago/retailiq/hadoop/*.java
jar cf retailiq-winfs.jar -C build .
echo "Built $(pwd)/retailiq-winfs.jar"
