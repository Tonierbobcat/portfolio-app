#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

echo "Pulling latest changes..."
git pull --ff-only

# Use normal Docker access when available, otherwise request sudo.
if docker info >/dev/null 2>&1; then
    docker_cmd=(docker)
else
    docker_cmd=(sudo docker)
fi

echo "Validating Docker Compose configuration..."
"${docker_cmd[@]}" compose config --quiet

echo "Rebuilding and starting services..."
"${docker_cmd[@]}" compose up -d --build --wait

"${docker_cmd[@]}" compose ps
echo "Update complete."
