#!/usr/bin/env bash
# Only fixed candidate names may be added. Never overwrite, delete or promote.
set -euo pipefail
cd packages
root=https://dist.apache.org/repos/dist
auth=(--non-interactive --no-auth-cache)
if [[ -n ${SVN_TEST_ROOT:-} ]]; then
  [[ $SVN_TEST_ROOT == file:///* ]]
  root=$SVN_TEST_ROOT
else
  [[ -n $SVN_USERNAME && -n $SVN_PASSWORD ]]
  auth+=(--username "$SVN_USERNAME" --password-from-stdin)
fi
url="$root/dev/hugegraph/1.8.0"
rev=$(svn info --show-item revision "$url")
existing=$(svn list -r "$rev" "$url")
source_hash=$(svn cat -r "$rev" "$url/apache-hugegraph-computer-1.8.0-src.tar.gz" | sha512sum)
[[ ${source_hash%% *} == "$COMPUTER_SHA512" ]] || { echo 'Computer source changed'; exit 1; }
ops=()
for arch in amd64 arm64; do
  for suffix in '' .asc .sha512; do
    file="apache-hugegraph-vermeer-linux-$arch-1.8.0.tar.gz$suffix"
    if grep -Fxq "$file" <<< "$existing"; then echo "Already present: $file"; exit 1; fi
    test -s "$file"
    ops+=(put "$file" "$url/$file")
  done
done
svnmucc "${auth[@]}" -r "$rev" -m "Add Vermeer Linux candidates for 1.8.0" "${ops[@]}" <<< "${SVN_PASSWORD:-}"
