"""Verify the latest stable release, or the exact stable release from GitHub."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

REPO = "HSSNK/HSSNK-Gallery-Downloads"
PACKAGE = "nl.hssnk.unraidgallery"
# Public signing certificate shared by the verified v1.1.0 and v1.1.1 assets.
CERT = "813bbac2dd85fd2ff26dceda084c22c6a0da047bfffacb95b4ee9a5bf03fb8de"


def check(ok, label):
    if not ok:
        raise SystemExit("Failed: " + label)


def fetch(path, mime="application/vnd.github+json"):
    return subprocess.check_output([
        "gh", "api", "--hostname", "github.com", "-H", "Accept: " + mime,
        "repos/" + REPO + "/releases/" + path,
    ])


def verify():
    check(os.environ["GITHUB_REPOSITORY"] == REPO, "repository")
    release = "latest"
    if os.environ["GITHUB_EVENT_NAME"] == "release":
        event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes())
        release = str(int(event["release"]["id"]))
    info = json.loads(fetch(release))
    tag = info["tag_name"]
    check(not info["draft"] and not info["prerelease"] and re.fullmatch(r"v\d+\.\d+\.\d+", tag), "stable tag")

    def get(name, limit):
        entries = [a for a in info["assets"] if a["name"] == name]
        check(len(entries) == 1, name)
        asset = entries[0]
        check(asset["state"] == "uploaded" and 0 < asset["size"] <= limit, "asset size")
        data = fetch("assets/" + str(int(asset["id"])), "application/octet-stream")
        check(len(data) == asset["size"] and asset["digest"] == "sha256:" + hashlib.sha256(data).hexdigest(), "GitHub digest")
        return data

    apk = get("UnraidGallery.apk", 200_000_000)
    sha = hashlib.sha256(apk).hexdigest()
    check(get("SHA256SUMS.txt", 4096).decode().split() == [sha, "UnraidGallery.apk"], "SHA256SUMS")
    meta = json.loads(get("update.json", 16384))
    check(meta["schema"] == 1 and meta["channel"] == "stable" and meta["applicationId"] == PACKAGE, "channel")
    check(meta["versionName"] == tag[1:] and meta["sha256"] == sha and meta["size"] == len(apk), "manifest")
    tools = Path(os.environ["ANDROID_HOME"]) / "build-tools" / "35.0.0"
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "download.apk"
        path.write_bytes(apk)
        env = os.environ.copy()
        env.pop("GH_TOKEN", None)
        certs = subprocess.check_output([tools / "apksigner", "verify", "--print-certs", path], text=True, env=env)
        signers = re.findall(r"^Signer #\d+ certificate SHA-256 digest: ([a-f0-9]+)$", certs, re.M)
        check(signers == [CERT], "signing certificate")
        info = subprocess.check_output([tools / "aapt", "dump", "badging", path], text=True, env=env)
        name = re.search(r"^package: name='([^']+)' versionCode='(\d+)' versionName='([^']+)'", info, re.M)
        check(name and name.groups() == (PACKAGE, str(meta["versionCode"]), tag[1:]), "package and version")
        sdk = re.search(r"^sdkVersion:'(\d+)'", info, re.M)
        check(sdk and int(sdk[1]) == meta["minSdk"], "minimum SDK")
    print("Verified", tag, "APK and metadata")


if __name__ == "__main__":
    verify()
