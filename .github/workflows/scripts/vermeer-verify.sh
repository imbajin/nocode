#!/usr/bin/env bash
# Both native builds must have delivered distinct digests for this run attempt.
set -euo pipefail
[[ $AMD64 =~ ^[0-9a-f]{128}$ && $ARM64 =~ ^[0-9a-f]{128}$ && $AMD64 != "$ARM64" ]] || {
  echo 'Expected distinct SHA-512 digests from both native builds' >&2
  exit 1
}

mkdir packages
cd packages
for arch in amd64 arm64; do
  file="apache-hugegraph-vermeer-linux-$arch-1.8.0.tar.gz"
  cp "../incoming/vermeer-$arch-$GITHUB_RUN_ATTEMPT/$file" .
  key=${arch^^}
  echo "${!key}  $file" > "$file.sha512"
  sha512sum -c "$file.sha512"
done
