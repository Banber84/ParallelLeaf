#!/usr/bin/env bash
# @contributor Banber84

set -euo pipefail

deploy_root="$1"
smoke_url="$2"
export STAGING_WEB_IMAGE="$3"
export STAGING_BACKEND_IMAGE="$4"
export STAGING_MYSQL_IMAGE="$5"
release_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
compose=(
  docker compose --project-name parallelleaf-staging
  --env-file "$deploy_root/.env"
  -f "$release_dir/compose.yaml" -f "$release_dir/compose.staging.yaml"
)

"${compose[@]}" config --quiet

# 通过标准输入接收限时下载链接，避免把链接放进进程参数。
IFS= read -r download_url
[[ "$download_url" == https://* ]]
bundle_dir="$(mktemp -d "$deploy_root/.image-bundle.XXXXXX")"
trap 'rm -rf "$bundle_dir"' EXIT
printf 'url = "%s"\n' "$download_url" |
  curl --config - --fail --silent --show-error --location --proto '=https' \
    --connect-timeout 15 --max-time 1200 --output "$bundle_dir/images.zip"
python3 - "$bundle_dir/images.zip" <<'PY' | docker image load
import shutil
import sys
from zipfile import ZipFile

with ZipFile(sys.argv[1]) as bundle, bundle.open("parallelleaf-images.tar.gz") as image:
    shutil.copyfileobj(image, sys.stdout.buffer)
PY
docker image inspect "$STAGING_WEB_IMAGE" "$STAGING_BACKEND_IMAGE" "$STAGING_MYSQL_IMAGE" >/dev/null

if "${compose[@]}" up -d --no-build --pull never --wait --wait-timeout 180 &&
  python3 "$release_dir/scripts/smoke_staging.py" "$smoke_url" "$release_dir/backend/tests/fixtures/harbor.txt"; then
  printf '%s\n' "${STAGING_BACKEND_IMAGE##*:}" > "$deploy_root/.deployed-sha"
else
  "${compose[@]}" ps -a
  "${compose[@]}" logs --no-color --tail=80 db migrate api worker web
  exit 1
fi
