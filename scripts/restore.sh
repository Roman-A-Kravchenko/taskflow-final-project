#!/usr/bin/env bash
set -euo pipefail
file=${1:?Specify dump filename}
target=${2:?Specify an unused recovery database}
[[ $target =~ ^recovery_[a-z0-9_]+$ ]] || exit 2
docker compose exec -T db createdb -U taskflow "$target"
docker compose exec -T db pg_restore --single-transaction --exit-on-error -U taskflow -d "$target" < "$file"
