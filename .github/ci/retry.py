"""Decide whether a missing release needs another build on master."""
import json
import re
import subprocess
import sys


def should_build(version, runs):
    matches = [r for r in runs if r["displayTitle"] == f"Release {version}"]
    if not matches:
        return True
    if any(r["status"] != "completed" for r in matches):
        return False
    latest = max(matches, key=lambda r: r["databaseId"])
    sha = latest["headSha"]
    if latest["conclusion"] != "failure" or not re.fullmatch("[0-9a-f]{40}", sha):
        return False
    series = version.rsplit(".", 1)[0]
    paths = ["build.sh", "util/vars.sh", "variants", f"addins/{series}.sh",
             f"patches/ffmpeg/{version}", ".github/ci/artifacts.py",
             ".github/workflows/build.yaml", ".github/workflows/release.yml"]
    if series == "8.0":  # util/vars.sh maps 8.0.x builds to the 8.1 addin.
        paths.append("addins/8.1.sh")
    diff = subprocess.run(["git", "diff", "--quiet", sha, "HEAD", "--", *paths])
    if diff.returncode not in (0, 1):
        if subprocess.run(["git", "cat-file", "-e", f"{sha}^{{commit}}"],
                          stderr=subprocess.DEVNULL).returncode:
            print(f"Skipping {version}: previous commit {sha} unavailable", file=sys.stderr)
            return False
        diff.check_returncode()
    return diff.returncode == 1


if __name__ == "__main__":
    runs = json.load(sys.stdin)
    for version in dict.fromkeys(sys.argv[1:]):
        if should_build(version, runs):
            print(version)
