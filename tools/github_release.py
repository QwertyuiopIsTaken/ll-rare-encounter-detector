"""Publish a prerelease using existing GitHub credentials, without logging them."""
import argparse
import http.client
import json
import os
from pathlib import Path
import subprocess
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

REPOSITORY = "QwertyuiopIsTaken/ll-rare-encounter-detector"
API = "https://api.github.com/repos/" + REPOSITORY


def token():
    value = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if value:
        return value
    result = subprocess.run(["git", "credential", "fill"],
        input="protocol=https\nhost=github.com\n\n", text=True, capture_output=True,
        env=os.environ | {"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "Never"}, timeout=30)
    if result.returncode:
        raise RuntimeError("No existing GitHub credentials available. Sign in to GitHub CLI or Git first.")
    credentials = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)
    if not credentials.get("password"):
        raise RuntimeError("Git did not return a GitHub credential")
    return credentials["password"]


class GitHub:
    def __init__(self):
        self.headers = {"Authorization": "Bearer " + token(), "Accept": "application/vnd.github+json",
                        "User-Agent": "LoomianEncounterDetector-release"}

    def request(self, method, path, data=None):
        body = json.dumps(data).encode() if data is not None else None
        request = Request(API + path, data=body,
            headers=self.headers | {"Content-Type": "application/json"}, method=method)
        with urlopen(request, timeout=60) as response:
            return json.load(response)

    def upload(self, url, path):
        parsed = urlsplit(url.split("{", 1)[0])
        if parsed.scheme != "https" or parsed.hostname != "uploads.github.com":
            raise ValueError("Unexpected GitHub upload host")
        connection = http.client.HTTPSConnection(parsed.hostname, timeout=300)
        target = parsed.path + "?name=" + quote(path.name)
        try:
            connection.putrequest("POST", target)
            for key, value in (self.headers | {"Content-Type": "application/octet-stream",
                                              "Content-Length": str(path.stat().st_size)}).items():
                connection.putheader(key, value)
            connection.endheaders()
            with path.open("rb") as source:
                while block := source.read(1024 * 1024):
                    connection.send(block)
            response = connection.getresponse()
            result = json.loads(response.read())
            if response.status != 201:
                raise RuntimeError(f"Upload failed ({response.status}): {result.get('message', 'unknown error')}")
            return result
        finally:
            connection.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true", help="Read repository visibility and release names only")
    parser.add_argument("--tag")
    parser.add_argument("--target", help="Already pushed source commit")
    parser.add_argument("--notes", type=Path)
    parser.add_argument("--asset", action="append", type=Path, default=[])
    args = parser.parse_args()
    github = GitHub()
    if args.list:
        repo = github.request("GET", "")
        releases = github.request("GET", "/releases?per_page=100")
        print(json.dumps({"repository": repo["full_name"], "private": repo["private"],
                          "releases": [{"tag": r["tag_name"], "draft": r["draft"]} for r in releases]}))
        return
    if not args.tag or not args.target or not args.notes or not args.asset:
        parser.error("--tag, --target, --notes and at least one --asset are required")
    for path in args.asset:
        if not path.is_file():
            parser.error(f"Missing asset: {path}")
    # Keep the release a draft until all artifacts are successfully uploaded.
    data = {"tag_name": args.tag, "target_commitish": args.target,
        "name": f"Loomian Encounter Detector {args.tag} — Windows beta", "body": args.notes.read_text(encoding="utf-8"),
        "draft": True, "prerelease": True}
    existing = [item for item in github.request("GET", "/releases?per_page=100") if item["tag_name"] == args.tag]
    if existing:
        release = existing[0]
        if not release["draft"] or release["target_commitish"] != args.target:
            raise RuntimeError("This tag already has a different or published release; choose a new version")
        release = github.request("PATCH", f"/releases/{release['id']}", data)
    else:
        release = github.request("POST", "/releases", data)
    uploaded = []
    for path in args.asset:
        matches = [item for item in release.get("assets", []) if item["name"] == path.name]
        if matches:
            import hashlib
            with path.open("rb") as source:
                digest = "sha256:" + hashlib.file_digest(source, "sha256").hexdigest()
            if matches[0].get("digest") != digest:
                raise RuntimeError("An existing draft asset has a different checksum; no files were replaced")
            asset = matches[0]
        else:
            asset = github.upload(release["upload_url"], path)
        uploaded.append({"name": asset["name"], "bytes": asset["size"], "url": asset["browser_download_url"]})
        print(json.dumps({"uploaded": path.name, "bytes": asset["size"]}), flush=True)
    release = github.request("PATCH", f"/releases/{release['id']}", {"draft": False, "prerelease": True})
    print(json.dumps({"release": release["html_url"], "assets": uploaded}), flush=True)


if __name__ == "__main__":
    main()
