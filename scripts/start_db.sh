#!/usr/bin/env bash
# Start the local Postgres and make sure the project database exists.
# Safe to run any number of times. One database per company: scripts/start_db.sh drive_rag_acme
set -euo pipefail
DB=${1:-drive_rag}

if ! ls /usr/share/postgresql/16/extension/vector.control >/dev/null 2>&1; then
  apt-get install -y -qq postgresql-16-pgvector >/dev/null
fi
pg_ctlcluster 16 main start 2>/dev/null || true
until pg_isready -q -h localhost; do sleep 1; done

su postgres -c "psql -tAc \"select 1 from pg_roles where rolname='rag'\"" | grep -q 1 \
  || su postgres -c "psql -q -c \"create user rag with password 'rag'\""
su postgres -c "psql -tAc \"select 1 from pg_database where datname='$DB'\"" | grep -q 1 \
  || su postgres -c "psql -q -c \"create database $DB owner rag\""
su postgres -c "psql -q -d $DB -c 'create extension if not exists vector; create extension if not exists unaccent;'"
echo "Postgres ready: $DB (vector + unaccent)"
