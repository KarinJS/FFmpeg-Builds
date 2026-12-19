"""Plan missing FFmpeg jobs and collect verified release archives. Python 3.11+."""
import hashlib
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

TARGETS = {"linux64": "linux-x64", "linuxarm64": "linux-arm64",
           "win64": "win32-x64", "winarm64": "win32-arm64"}
VARIANTS = ("gpl", "lgpl", "gpl-shared", "lgpl-shared")
WORKFLOWS = {".github/workflows/build.yaml", ".github/workflows/release.yml"}


def command(*args):
    return subprocess.check_output(args, text=True).strip()


def api(path):
    return json.loads(command("gh", "api", f"repos/{os.environ['GITHUB_REPOSITORY']}/actions/{path}"))


def source_commit(version):
    match = re.fullmatch(r"([0-9]+\.[0-9]+)\.(0|[1-9][0-9]*)", version)
    if not match or not Path(f"addins/{match[1]}.sh").is_file():
        raise ValueError(f"Unsupported version: {version}")
    tag = "refs/tags/n" + (match[1] if match[2] == "0" else version)
    refs = command("git", "ls-remote", "--tags", "https://github.com/FFmpeg/FFmpeg.git",
                   tag, tag + "^{}")
    commits = {ref: sha for sha, ref in (line.split() for line in refs.splitlines())}
    commit = commits.get(tag + "^{}") or commits.get(tag, "")
    if not re.fullmatch("[a-f0-9]{40}", commit):
        raise ValueError(f"Cannot resolve {tag}")
    return commit


def pinned_image(target, variant, version):
    image = command("bash", "-ec", "source util/vars.sh; ffbuild_remote_image",
                    "plan", target, variant, version)
    info = command("docker", "buildx", "imagetools", "inspect", image)
    digest = re.search(r"^Digest:\s+(sha256:[0-9a-f]{64})\s*$", info, re.M)
    if not digest:
        raise ValueError(f"Missing image digest: {image}")
    return image.removesuffix(":latest") + "@" + digest[1]


def filename(version, target, variant):
    return f"ffmpeg-{version}-{TARGETS[target]}-{variant}.tar.xz"


def trusted(run):
    return ((run.get("head_repository") or {}).get("full_name") == os.environ["GITHUB_REPOSITORY"]
            and run["head_branch"] == "master" and run["event"] == "workflow_dispatch"
            and run["path"] in WORKFLOWS and run["status"] == "completed")


def reusable(name):
    # Only immutable artifacts uploaded after a successful build step. Sibling jobs may have failed.
    for item in api(f"artifacts?name={name}&per_page=100")["artifacts"]:
        if item["name"] != name or item["expired"] or not item.get("digest"):
            continue
        origin = item.get("workflow_run") or {}
        if origin.get("head_branch") != "master" or not origin.get("id"):
            continue
        # A full rerun keeps its run ID. Retain matching artifacts from earlier attempts.
        if str(origin["id"]) == os.environ["GITHUB_RUN_ID"]:
            if int(os.environ.get("GITHUB_RUN_ATTEMPT", "1")) > 1:
                return item["id"]
            continue
        if trusted(api(f"runs/{origin['id']}")):
            return item["id"]
    return None


def plan(version):
    sha = source_commit(version)
    # Document-only changes and patches for other versions do not invalidate builds.
    inputs = command("git", "ls-tree", "-r", "HEAD", "--", "build.sh", "util/vars.sh",
                     "variants", "addins", f"patches/ffmpeg/{version}", ".github/ci/artifacts.py",
                     ".github/workflows/build.yaml")

    def resolve(pair):
        target, variant = pair
        image = pinned_image(target, variant, version)
        key = hashlib.sha256(f"{inputs}\n{sha}\n{image}".encode()).hexdigest()
        name = f"ffmpeg-{version}-{target}-{variant}-{key}"
        return dict(target=target, variant=variant, image=image, source=sha,
                    name=name, artifact=reusable(name))

    with ThreadPoolExecutor(max_workers=4) as pool:
        return list(pool.map(resolve, itertools.product(TARGETS, VARIANTS)))


def write_plan(rows):
    missing = [{k: v for k, v in r.items() if k != "artifact"}
               for r in rows if not r["artifact"]]
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as out:
        print(f"Source {rows[0]['source']} · reuse {len(rows)-len(missing)} · missing {len(missing)}", file=out)
        for r in rows:
            print(f"- {r['target']} {r['variant']} → {r['artifact'] or 'missing'}", file=out)
    if missing and os.environ.get("BUILD_MISSING") != "true":
        raise SystemExit("Missing artifacts: " + ", ".join(r["name"] for r in missing))
    with open(os.environ["GITHUB_OUTPUT"], "a") as out:
        print("plan=" + json.dumps(rows), file=out)
        print("matrix=" + json.dumps({"include": missing}), file=out)
        print(f"count={len(missing)}", file=out)


def unpack(stream, digest, destination):
    stream.seek(0)
    if "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest() != digest:
        raise ValueError("Artifact digest mismatch")
    with zipfile.ZipFile(stream) as archive:
        if archive.namelist() != [destination.name] or not archive.infolist()[0].file_size:
            raise ValueError(f"Expected only {destination.name}")
        with archive.open(destination.name) as src, destination.open("xb") as dst:
            shutil.copyfileobj(src, dst)


def collect(version, rows):
    expected = set(itertools.product(TARGETS, VARIANTS))
    if len(rows) != len(expected) or {(r["target"], r["variant"]) for r in rows} != expected:
        raise ValueError("Incomplete or duplicated matrix")
    run = os.environ["GITHUB_RUN_ID"]
    current = api(f"runs/{run}/artifacts?per_page=100")["artifacts"]
    directory = Path("artifacts")
    directory.mkdir()

    def download(r):
        if r["artifact"]:
            item = api(f"artifacts/{r['artifact']}")
        else:
            item, = [a for a in current if a["name"] == r["name"]]
        if item["expired"] or item["name"] != r["name"]:
            raise ValueError(f"Invalid artifact for {r['name']}")
        dest = directory / filename(version, r["target"], r["variant"])
        url = f"repos/{os.environ['GITHUB_REPOSITORY']}/actions/artifacts/{item['id']}/zip"
        with tempfile.TemporaryFile() as stream:
            subprocess.run(["gh", "api", url], stdout=stream, check=True)
            unpack(stream, item["digest"], dest)

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(download, rows))


if __name__ == "__main__":
    version = os.environ["VERSION"]
    if sys.argv[1] == "plan":
        write_plan(plan(version))
    elif sys.argv[1] == "collect":
        collect(version, json.loads(os.environ["PLAN"]))
