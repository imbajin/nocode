#!/usr/bin/env bash
set -euo pipefail

arch=$1
[[ "$arch" == "$(go env GOHOSTARCH)" ]]
src=source/apache-hugegraph-computer-1.8.0-src/vermeer
check="$PWD/doc/dist/release-smoke.py"
root=apache-hugegraph-vermeer-linux-$arch-1.8.0
python3 "$check" vermeer-source "$src" 1.8.0
(cd "$src" && bash build.sh "$arch")
mkdir packages
cp "$src/output/$root.tar.gz" packages/
(cd packages && sha512sum "$root.tar.gz" >> "$GITHUB_STEP_SUMMARY")
python3 "$check" extract "packages/$root.tar.gz" smoke
cd "smoke/$root"
python3 "$check" vermeer . "$arch"
python3 "$check" release-notices .
for file in README.md README.zh-CN.md licenses/LICENSE-Go.txt; do test -s "$file"; done
./supervisord version
./vermeer --env=master -http_peer=127.0.0.1:16688 -grpc_peer=127.0.0.1:16689 \
  -master_peer=127.0.0.1:16689 > ../master.log 2>&1 &
pid=$!
trap 'kill "$pid" 2>/dev/null || :; wait "$pid" || :' EXIT
for ((i=0;i<45;i++)); do
  kill -0 "$pid" || break
  if curl -fs --max-time 2 http://127.0.0.1:16688/api/v1/healthcheck | jq -e '.code == 200'; then
    kill -0 "$pid"
    exit 0
  fi
  sleep 1
done
tail -30 ../master.log
exit 1
