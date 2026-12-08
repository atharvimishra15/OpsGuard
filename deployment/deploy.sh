#!/bin/sh
set -eu

IMAGE_TAG="${1:-}"
if [ -z "$IMAGE_TAG" ]; then
    echo "Usage: deploy.sh <image-tag>" >&2
    exit 2
fi

CONTAINER_NAME="${OPSGUARD_CONTAINER_NAME:-opsguard-container}"
NETWORK_NAME="${OPSGUARD_DOCKER_NETWORK:-opsguard-network}"
APP_PORT="${OPSGUARD_APP_PORT:-5000}"

echo "Preparing deployment of $IMAGE_TAG"
docker stop "$CONTAINER_NAME" >/dev/null 2>&1 || true
docker rm -f "$CONTAINER_NAME" >/dev/null 2>&1 || true
docker run -d \
    --name "$CONTAINER_NAME" \
    --network "$NETWORK_NAME" \
    -p "$APP_PORT:5000" \
    "$IMAGE_TAG"
