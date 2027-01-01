#!/usr/bin/env bash
# End-to-end test: the integration and the blueprint in a fresh Home Assistant container,
# against a pretend gateway, on an internal Docker network without internet.
#
#   tests/e2e/run.sh ghcr.io/home-assistant/home-assistant:stable
#
# Fails when a check in driver.py fails, or when Home Assistant logs a warning or error about
# the integration, such as a deprecated call.
set -euo pipefail

image=${1:?usage: run.sh <home assistant image>}
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
name=wv-e2e-$$
work=$(mktemp -d)

cleanup() {
  status=$?
  if [ "$status" -ne 0 ] && docker inspect "$name-ha" >/dev/null 2>&1; then
    echo "--- last lines of the Home Assistant log"
    docker logs --tail 80 "$name-ha" 2>&1 || true
  fi
  docker rm -f "$name-ha" "$name-gw" >/dev/null 2>&1 || true
  docker network rm "$name" >/dev/null 2>&1 || true
  exit "$status"
}
trap cleanup EXIT

mkdir -p "$work/config/custom_components" "$work/config/blueprints/automation"
cp -R "$root/custom_components/woonveilig" "$work/config/custom_components/"
cp -R "$root/blueprints/automation/lvo12" "$work/config/blueprints/automation/"
cp "$here/configuration.yaml" "$work/config/"
touch "$work/config/automations.yaml"

docker network create --internal "$name" >/dev/null
docker run -d --name "$name-gw" --network "$name" --network-alias gateway \
  -v "$root/tests/fixtures:/fixtures:ro" -v "$here:/e2e:ro" --entrypoint sh "$image" \
  -c 'python3 /e2e/gateway.py & echo $! > /tmp/http.pid; exec python3 /e2e/closed.py' >/dev/null
docker run -d --name "$name-ha" --network "$name" --network-alias ha \
  -v "$work/config:/config" "$image" >/dev/null
echo "Home Assistant $(docker run --rm --entrypoint python3 "$image" -c \
  'from homeassistant.const import __version__; print(__version__)')"

drive() {
  echo "== $1"
  docker run --rm --network "$name" -v "$work:/work" -v "$here:/e2e:ro" \
    --entrypoint python3 "$image" /e2e/driver.py "$1"
}

drive setup
docker exec "$name-gw" sh -c 'kill "$(cat /tmp/http.pid)"'  # web interface switched off
drive closed
docker exec -d "$name-gw" python3 /e2e/gateway.py  # and on again
drive recovered
drive alarm

echo "== log"
docker logs "$name-ha" > "$work/ha.log" 2>&1
expected='has not been tested by Home Assistant|Error fetching woonveilig data'
problems=$(grep -i 'woonveilig' "$work/ha.log" | grep -E 'WARNING|ERROR|CRITICAL' \
  | grep -v -E "$expected" || true)
if grep -A 40 'Traceback' "$work/ha.log" | grep 'custom_components/woonveilig' >/dev/null; then
  problems+=$'\nA traceback goes through custom_components/woonveilig'
fi
if [ -n "$problems" ]; then
  echo "Home Assistant logged problems with the integration:"
  echo "$problems"
  exit 1
fi
echo "  ok: no warnings or errors about the integration"
