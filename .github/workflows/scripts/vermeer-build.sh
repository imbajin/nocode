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
python3 "$check" extract "packages/$root.tar.gz" smoke
cd "smoke/$root"
python3 "$check" vermeer . "$arch"
python3 "$check" release-notices .
for file in README.md README.zh-CN.md licenses/LICENSE-Go.txt; do test -s "$file"; done
timeout 10 ./supervisord version
get() { curl --noproxy '*' -fs --max-time 2 "http://127.0.0.1:$1"; }
pids=()
trap 'kill "${pids[@]}" 2>/dev/null || :; wait || :' EXIT
start() {
  local mode=$1 port=$2 peer=$3 auth=$4
  (
    # Masters cannot share a database lock.
    if [[ $auth == token ]]; then
      mkdir ../ui
      cp -R vermeer config ../ui/
      cd ../ui
    fi
    exec timeout -k 5 90 ./vermeer --env="$mode" -auth="$auth" -http_peer="127.0.0.1:$port" \
      -grpc_peer="127.0.0.1:$((port+1))" -master_peer="127.0.0.1:$peer"
  ) > "../$port.log" 2>&1 &
  pids+=("$!")
}

# Only token mode serves the embedded UI. Probe it without a login.
start master 16688 16689 none
start master 16888 16889 token
start worker 16788 16689 none
deadline=$((SECONDS+45))
while ((SECONDS < deadline)); do
  if get 16688/api/v1/healthcheck | jq -e '.code == 200' >/dev/null &&
     get 16788/healthcheck | jq -e '.code == 200' >/dev/null &&
     get 16688/api/v1/workers | jq -e 'any(.workers[]; .state == "READY" and
       .version == "1.8.0" and .grpc_peer == "127.0.0.1:16789")' >/dev/null &&
     get 16888/ | grep -F 'id="admin_token"' >/dev/null &&
     get 16888/ui/lib/jquery-3.5.1.min.js | grep -F 'jQuery v3.5.1' >/dev/null; then
    for pid in "${pids[@]}"; do kill -0 "$pid"; done
    echo "Verified $arch Master, Worker registration and embedded UI"
    exit 0
  fi
  sleep 1
done
tail -n 15 ../16*.log
exit 1
