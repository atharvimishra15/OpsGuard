#!/bin/sh
set -eu

CONTAINER_NAME="${OPSGUARD_CONTAINER_NAME:-opsguard-container}"
NETWORK_NAME="${OPSGUARD_DOCKER_NETWORK:-opsguard-network}"
APP_PORT="${OPSGUARD_APP_PORT:-5000}"
STABLE_IMAGE_FILE="${OPSGUARD_STABLE_IMAGE_FILE:-deployment/.stable-image}"
HEALTH_URL="${APP_HEALTH_URL:-http://opsguard-container:5000/health}"

if [ ! -f "$STABLE_IMAGE_FILE" ]; then
    echo "Rollback denied: no verified stable image found in $STABLE_IMAGE_FILE" >&2
    exit 1
fi

STABLE_IMAGE="$(tr -d '[:space:]' < "$STABLE_IMAGE_FILE")"
if [ -z "$STABLE_IMAGE" ]; then
    echo "Rollback denied: stable image file is empty" >&2
    exit 1
fi

FAILED_IMAGE="$(docker inspect -f '{{.Config.Image}}' "$CONTAINER_NAME" 2>/dev/null || true)"
if [ "$FAILED_IMAGE" = "$STABLE_IMAGE" ]; then
    echo "Stable image $STABLE_IMAGE is already running"
    exit 0
fi

echo "Rolling back from ${FAILED_IMAGE:-unknown} to $STABLE_IMAGE"
docker stop "$CONTAINER_NAME" >/dev/null 2>&1 || true
docker rm -f "$CONTAINER_NAME"
docker run -d \
    --name "$CONTAINER_NAME" \
    --network "$NETWORK_NAME" \
    -p "$APP_PORT:5000" \
    "$STABLE_IMAGE"

for attempt in $(seq 1 10); do
    if docker run --rm --network "$NETWORK_NAME" \
        curlimages/curl:8.12.1 -fsS "$HEALTH_URL" >/dev/null 2>&1; then
        echo "Rollback succeeded and application health was verified"
        exit 0
    fi
    sleep 2
done

echo "Rollback completed but post-rollback health verification failed" >&2
exit 1
