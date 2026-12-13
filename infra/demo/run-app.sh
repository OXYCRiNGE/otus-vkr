#!/bin/sh
set -eu
export POSTGRES_PASSWORD="$(cat /secrets/pg/value)"
export NEO4J_PASSWORD="$(cat /secrets/neo/value)"
export QDRANT_API_KEY="$(cat /secrets/qdrant/value)"
exec "$@"
