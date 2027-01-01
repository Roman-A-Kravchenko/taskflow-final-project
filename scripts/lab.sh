#!/usr/bin/env bash
# A fresh project name, volume, network and local port on every run.
set -euo pipefail
export COMPOSE_PROJECT_NAME=tflab$(date +%s)$$
export TASKFLOW_PORT=${LAB_PORT:-18080}
export COMPOSE_PARALLEL_LIMIT=1
export PYTHONUNBUFFERED=1
dir=${1:-$(mktemp -d)}
mkdir -p "$dir"
echo "$dir"
test ! -e "$dir/index.txt"
exec > >(tee "$dir/index.txt") 2>&1
record(){
    local step=$1 code=0
    shift
    echo "$(date -Is) $step $*"
    "$@" >"$dir/$step.txt" 2>&1 || code=$?
    echo "$(date -Is) $step exit=$code"
    if ((code)); then tail -20 "$dir/$step.txt"; return "$code"; fi
}
cleanup(){
    docker compose logs --tail 8 >"$dir/end.txt" 2>&1 || true
    docker compose down -v --rmi local
}
git rev-parse HEAD
git status --porcelain --untracked-files=no
echo "project=$COMPOSE_PROJECT_NAME port=$TASKFLOW_PORT"
uname -sm
grep PRETTY_NAME /etc/os-release
docker compose version
docker version --format '{{.Server.Version}}'
nproc
free -h
df -h .
uptime
python3 scripts/init_env.py
trap cleanup EXIT
record start docker compose up --wait --wait-timeout 120 -d --build
record ps docker compose ps
record tests docker compose exec -T api python -m unittest discover -s tests -v
record scenario python3 scripts/check_history.py
record mutations docker compose exec -T api python tests/mutations.py
record load python3 scripts/load.py
record drill python3 scripts/drill.py
record audit python3 scripts/audit.py
free -h
df -h .
uptime
