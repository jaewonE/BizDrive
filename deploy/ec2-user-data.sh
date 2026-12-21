#!/bin/bash
# EC2(Ubuntu 24.04) 첫 부팅 때 Docker를 설치한다.
set -euo pipefail
apt-get update
apt-get install -y docker.io docker-compose-v2 rsync
systemctl enable --now docker
usermod -aG docker ubuntu
# 2GB 스왑. 이미지 빌드와 OCR이 겹칠 때 메모리 부족으로 죽지 않게 한다
fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
echo '/swapfile none swap sw 0 0' >> /etc/fstab
