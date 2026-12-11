#!/bin/bash
set -eo pipefail

cd "$(dirname "$0")"

DOCKERFILE_PATH="./Dockerfile"
IMAGE_NAME="call518/squid-openssl"
TAGS="latest"

echo "=== Building Docker Image: ${IMAGE_NAME} ==="

# Build image with temporary tag
docker build \
    --pull \
    --no-cache \
    -t "${IMAGE_NAME}:build" \
    -f "${DOCKERFILE_PATH}" .

# Detect actual Squid version
SQUID_INFO=$(docker run --rm \
    --entrypoint /usr/sbin/squid-openssl \
    "${IMAGE_NAME}:build" -v 2>&1)

VERSION=$(echo "${SQUID_INFO}" | \
    awk '/Squid Cache: Version/ {print $4; exit}')

if [[ ! "${VERSION}" =~ ^[0-9]+(\.[0-9]+)+$ ]]; then
    echo "ERROR: Failed to detect Squid version."
    exit 1
fi

# Verify OpenSSL and SSL Bump support
if [[ "${SQUID_INFO}" != *"--with-openssl"* || \
      "${SQUID_INFO}" != *"--enable-ssl-crtd"* ]]; then
    echo "ERROR: OpenSSL or SSL Bump support is missing."
    exit 1
fi

echo
echo "=== Squid Version: ${VERSION} ==="

# Create version tag
docker tag "${IMAGE_NAME}:build" "${IMAGE_NAME}:${VERSION}"

# Create additional tags
for TAG in ${TAGS}
do
    docker tag "${IMAGE_NAME}:${VERSION}" "${IMAGE_NAME}:${TAG}"
done

# Remove temporary tag
docker image rm "${IMAGE_NAME}:build"

echo
docker images "${IMAGE_NAME}"
echo

read -r -p "Do you want to push the images to Docker Hub? (y/N): " answer

if [[ "$answer" == "y" || "$answer" == "Y" ]]; then

    echo "Pushing version ${VERSION}..."
    docker push "${IMAGE_NAME}:${VERSION}"

    for TAG in ${TAGS}
    do
        echo "Pushing tag ${TAG}..."
        docker push "${IMAGE_NAME}:${TAG}"
    done

else
    echo "Push skipped."
fi
