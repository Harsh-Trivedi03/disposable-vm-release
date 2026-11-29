#!/usr/bin/env bash
# One-time: install Docker CE on RHEL 10 and start it at every boot.
# Run:  sudo ./scripts/install-docker.sh
set -Eeuo pipefail
[[ $EUID -eq 0 ]] || { echo "Run with sudo: sudo ./scripts/install-docker.sh"; exit 1; }

if command -v docker >/dev/null 2>&1; then
    echo "Docker is already installed: $(docker --version)"
else
    echo "===== ADD DOCKER REPOSITORY ====="
    dnf -y install dnf-plugins-core
    dnf config-manager --add-repo https://download.docker.com/linux/rhel/docker-ce.repo

    echo "===== INSTALL DOCKER ====="
    dnf -y install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi

echo "===== START DOCKER NOW AND AT EVERY BOOT ====="
systemctl enable --now containerd.service docker.service
systemctl is-enabled docker.service
docker run --rm hello-world >/dev/null && echo "PASS: Docker works"
