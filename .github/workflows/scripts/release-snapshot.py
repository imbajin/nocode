#!/usr/bin/env python3
"""Collect a public, read-only HugeGraph release snapshot."""
import datetime
import json
import re
import subprocess
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

REPOSITORIES = {
    "server": "hugegraph", "toolchain": "hugegraph-toolchain",
    "ai": "hugegraph-ai", "computer": "hugegraph-computer",
}
BASE = "https://dist.apache.org/repos/dist/dev/hugegraph/"
STAGING = "https://repository.apache.org/content/repositories/"


def gh(path):
    return json.loads(subprocess.check_output(["gh", "api", path], text=True, timeout=45))


def svn(*args):
    return subprocess.check_output(["svn", "--non-interactive", "--no-auth-cache", *args],
                                   text=True, timeout=90)


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        hrefs = [value for key, value in attrs if key == "href"]
        if len(hrefs) != 1:
            return
        href = hrefs[0] or ""
        if href.startswith(STAGING):
            href = href[len(STAGING):]
        match = re.fullmatch(r"(orgapachehugegraph-[0-9]{1,12})/?", href)
        if match:
            self.ids.add(match.group(1))


def get_staging():
    request = urllib.request.Request(STAGING, headers={"User-Agent": "hugegraph-release-snapshot"})
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, request, fp, code, message, headers, url):
            raise RuntimeError("Unexpected Maven listing redirect")

    with urllib.request.build_opener(NoRedirect()).open(request, timeout=30) as response:
        if response.geturl() != STAGING or response.headers.get_content_type() != "text/html":
            raise RuntimeError("Unexpected Maven listing response")
        content = response.read(4_000_001)
    if len(content) > 4_000_000:
        raise RuntimeError("Maven listing exceeds size limit")
    html = content.decode("utf-8")
    if ("<title>Index of /repositories</title>" not in html
            or "<h1>Index of /repositories</h1>" not in html or "<base" in html.lower()):
        raise RuntimeError("Unexpected Maven listing")
    parser = Links()
    parser.feed(html)
    parser.close()
    return sorted(parser.ids, key=lambda entry: int(entry.rsplit("-", 1)[1]))


def get_ref(repo, branch):
    response = gh(f"repos/apache/{repo}/git/ref/heads/{branch}")
    if not isinstance(response, dict) or response.get("ref") != f"refs/heads/{branch}":
        raise ValueError(f"{repo}: unexpected branch ref")
    obj = response.get("object")
    if (not isinstance(obj, dict) or obj.get("type") != "commit"
            or not re.fullmatch(r"[0-9a-f]{40}", obj.get("sha", ""))):
        raise ValueError(f"{repo}: unexpected branch commit")
    return obj["sha"]


def snapshot(version):
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("Expected a numeric x.y.z release version")
    release = f"release-{version}"
    components = {}
    for component, repo in REPOSITORIES.items():
        project = gh(f"repos/apache/{repo}")
        default = project["default_branch"]
        candidate_sha = get_ref(repo, release)
        main_sha = get_ref(repo, default)
        comparison = gh(f"repos/apache/{repo}/compare/{candidate_sha}...{main_sha}")
        if (get_ref(repo, release) != candidate_sha or get_ref(repo, default) != main_sha
                or comparison["base_commit"]["sha"] != candidate_sha
                or gh(f"repos/apache/{repo}")["default_branch"] != default):
            raise RuntimeError(f"{repo}: branch changed during snapshot, retry")
        components[component] = {
            "repository": f"apache/{repo}", "release_branch": release, "release_sha": candidate_sha,
            "default_branch": default, "default_sha": main_sha,
            "default_ahead": comparison["ahead_by"], "default_behind": comparison["behind_by"],
            "comparison_status": comparison["status"],
        }
    target = BASE + version + "/"
    info = ET.fromstring(svn("info", "--xml", target))
    entry = info.find("entry")
    if (info.tag != "info" or entry is None or entry.get("kind") != "dir"
            or not re.fullmatch(r"[0-9]+", entry.get("revision", ""))
            or (entry.findtext("url") or "").rstrip("/") != target.rstrip("/")):
        raise ValueError("Invalid SVN info for candidate directory")
    revision = int(entry.attrib["revision"])
    listing = ET.fromstring(svn("list", "--xml", "--depth", "infinity", "-r", str(revision), f"{target}@{revision}"))
    directory = listing.find("./list")
    if (listing.tag != "lists" or directory is None
            or (directory.get("path") or "").rstrip("/") != target.rstrip("/")):
        raise ValueError("Invalid SVN directory listing")
    files = []
    for item in directory.findall("entry"):
        commit = item.find("commit")
        name = item.findtext("name")
        kind = item.get("kind")
        if (not name or not name.strip() or kind not in ("file", "dir") or commit is None
                or not re.fullmatch(r"[0-9]+", commit.get("revision", ""))
                or int(commit.get("revision")) > revision):
            raise ValueError("Invalid SVN directory entry")
        files.append({"name": name, "kind": kind, "last_changed_revision": int(commit.attrib["revision"])})
    return {
        "schema": 1,
        "observed_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "version": version, "components": components,
        "svn": {"url": target, "observed_revision": revision,
                "entries": files},
        "maven": {"visible_repositories": get_staging(),
                  "visibility": "Public listing only; open or private staging repositories may be absent."},
        "note": "Read-only observations, not a release freeze or an authorization to publish.",
    }


def main():
    if len(sys.argv) != 3:
        raise SystemExit("Usage: release-snapshot.py VERSION OUTPUT")
    result = snapshot(sys.argv[1])
    output = Path(sys.argv[2])
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(f"Snapshot written to {output}")
    for name, value in result["components"].items():
        print(f"{name}: {value['release_sha']} ({value['comparison_status']}, "
              f"ahead={value['default_ahead']}, behind={value['default_behind']})")
    print(f"SVN revision {result['svn']['observed_revision']}: {len(result['svn']['entries'])} entries")
    print("Visible staging: " + (", ".join(result["maven"]["visible_repositories"]) or "none"))
    print(result["maven"]["visibility"])


if __name__ == "__main__":
    main()
