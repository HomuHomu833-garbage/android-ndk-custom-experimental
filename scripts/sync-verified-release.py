import sys
import hashlib
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.parse import quote

UP = "HomuHomu833/android-ndk-custom"
EXP = "HomuHomu833-garbage/android-ndk-custom-experimental"

def gh(*args):
    return subprocess.check_output(["gh", *args], encoding="utf-8")

def api(path, paginate=False):
    if paginate:
        return [item for page in json.loads(gh("api", "--paginate", "--slurp", path)) for item in (page["jobs"] if isinstance(page, dict) else page)]
    return json.loads(gh("api", path))

def assets(release_id):
    return {item["name"]: item for item in api(f"repos/{UP}/releases/{release_id}/assets?per_page=100", True)}


def upload(release_id, path):
    token = os.environ["GH_TOKEN"]
    url = f"https://uploads.github.com/repos/{UP}/releases/{release_id}/assets?name={quote(path.name, safe='')}"
    result = subprocess.run(
        ["curl", "--fail-with-body", "--silent", "--show-error", "--config", "-",
         "--header", "Content-Type: application/octet-stream", "--data-binary", f"@{path}", url],
        input=f'header = "Authorization: Bearer {token}"' + chr(10),
        stdout=subprocess.PIPE, encoding="utf-8",
    )
    if result.returncode:
        print(result.stdout[:1000], file=sys.stderr)
        result.check_returncode()
    return json.loads(result.stdout)

def rename(asset, name):
    gh("api", "-X", "PATCH", f"repos/{UP}/releases/assets/{asset['id']}", "-f", f"name={name}")

def copy_asset(release_id, source, dest):
    name = source["name"]
    current = dest.get(name, {})
    if current.get("digest") == source["digest"]:
        return
    with tempfile.TemporaryDirectory() as directory:
        staged_name = f"sync-{source['id']}-{name}"
        path = Path(directory) / staged_name
        staged = dest.get(staged_name)
        if staged and staged["state"] == "starter":
            gh("api", "-X", "DELETE", f"repos/{UP}/releases/assets/{staged['id']}")
            staged = None
        if not staged:
            with path.open("wb") as stream:
                subprocess.run(["gh", "api", f"repos/{EXP}/releases/assets/{source['id']}", "-H", "Accept: application/octet-stream"], stdout=stream, check=True)
            with path.open("rb") as stream:
                digest = "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest()
            if digest != source["digest"]:
                raise RuntimeError(f"Download digest mismatch: {name}")
            staged = upload(release_id, path)
        if staged.get("digest") != source["digest"]:
            raise RuntimeError(f"Staged digest mismatch: {name}")
        if current:
            rename(current, f"backup-{current['id']}-{name}")
        try:
            rename(staged, name)
        except subprocess.CalledProcessError:
            names = assets(release_id)
            if current and name not in names:
                rename(current, name)
            raise
        if current:
            gh("api", "-X", "DELETE", f"repos/{UP}/releases/assets/{current['id']}")
        print(f"Copied {name}", flush=True)
        time.sleep(8)


def main(version):
    manifest = json.loads(Path("scripts/verified-release-manifest.json").read_text())
    tag = f"r{version}"
    expected = manifest[version]
    release_id = api(f"repos/{UP}/releases/tags/{tag}")["id"]
    dest = assets(release_id)
    for asset in expected:
        if asset["copy"]:
            copy_asset(release_id, asset, dest)
    dest = assets(release_id)
    for asset in expected:
        if dest.get(asset["name"], {}).get("digest") != asset["digest"]:
            raise RuntimeError(f"Upstream digest mismatch: {asset['name']}")
    print(f"{tag}: all {len(expected)} assets verified.", flush=True)

if __name__ == "__main__":
    main(sys.argv[1])
