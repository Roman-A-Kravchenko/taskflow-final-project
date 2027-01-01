#!/usr/bin/env bash
set -euo pipefail
umask 077
file=${1:?Specify a new dump filename}
set -C
docker compose exec -T db pg_dump -Fc -U taskflow taskflow > "$file"
docker compose exec -T db pg_restore -l < "$file" | grep 'TABLE DATA'
