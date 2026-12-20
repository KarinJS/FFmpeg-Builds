"""Render GitHub Releases from uploaded assets without changing tags or files."""
import json
import os
import re
import subprocess
import time

TAG = re.compile(r"v[0-9]+\.[0-9]+(?:\.[0-9]+)?")
START = "<!-- ffmpeg-builds:start -->"
END = "<!-- ffmpeg-builds:end -->"
LABELS = {"win32": "Windows", "linux": "Linux", "darwin": "macOS",
          "macos": "macOS", "android": "Android"}
VARIANTS = {"gpl": "GPL", "lgpl": "LGPL", "gpl-shared": "GPL Shared",
            "lgpl-shared": "LGPL Shared"}


def version_key(tag):
    parts = tuple(map(int, tag[1:].split(".")))
    return (*parts, 0) if len(parts) == 2 else parts


def render(release):
    version = release["tag_name"][1:]
    ref = "n" + (version.removesuffix(".0") if version.count(".") == 2 else version)
    upstream = "https://github.com/FFmpeg/FFmpeg"
    files = {a["name"]: a["browser_download_url"] for a in release["assets"]
             if a["state"] == "uploaded" and a["size"]}
    checksum = f"ffmpeg-{version}.sha256.txt"
    builds = {}
    for name, url in files.items():
        match = re.fullmatch(r"ffmpeg-" + re.escape(version) +
                             r"-([a-z0-9_]+)-([a-z0-9_]+)-(l?gpl(?:-shared)?)\.tar\.xz", name)
        if match:
            platform, arch, variant = match.groups()
            builds.setdefault((platform, arch), {})[variant] = url
    if not builds or checksum not in files:
        raise ValueError(f"Incomplete assets for {version}")
    lines = [START, f"[Source]({upstream}/tree/{ref}) · [Changelog]({upstream}/blob/{ref}/Changelog) · "
             f"[SHA-256]({files[checksum]})", "", "### Downloads", "",
             "Choose your operating system and CPU. For command-line use, start with **GPL**.",
             "", "| Platform | " + " | ".join(VARIANTS.values()) + " |", "|---|---|---|---|---|"]
    for platform, arch in sorted(builds, key=lambda p: (p[0] != "win32", p[0], p[1] != "x64", p[1])):
        row = builds[platform, arch]
        label = LABELS.get(platform, platform) + " " + ("ARM64" if arch == "arm64" else arch)
        cells = [f"[Download]({row[v]})" if v in row else "—" for v in VARIANTS]
        lines.append(f"| {label} | " + " | ".join(cells) + " |")
    lines.extend(["", "**LGPL** builds exclude GPL-only components. **Shared** builds include "
                  "separate FFmpeg libraries for dynamic linking.", "", "### Verify your download", "",
                  "Save the checksum file alongside the archive, then run with GNU coreutils:", "",
                  "```sh", f"sha256sum --check --ignore-missing {checksum}", "```", END])
    return "\n".join(lines)


def changes(release):
    tag = release["tag_name"]
    body = release["body"] or ""
    fields = {}
    if not body.strip():
        fields["body"] = render(release)
    elif body.count(START) == body.count(END) == 1 and body.index(START) < body.index(END):
        updated = body[:body.index(START)] + render(release) + body[body.index(END) + len(END):]
        if updated != body:
            fields["body"] = updated
    if release["name"] in (None, "", tag):
        fields["name"] = "FFmpeg " + tag[1:]
    return fields


def api(path, *options):
    return json.loads(subprocess.check_output(
        ["gh", "api", f"repos/{os.environ['GITHUB_REPOSITORY']}/releases{path}", *options]))


def sync():
    pages = api("?per_page=100", "--paginate", "--slurp")
    releases = [r for page in pages for r in page if not r["draft"] and not r["prerelease"]
                and TAG.fullmatch(r["tag_name"])]
    if not releases:
        return
    releases.sort(key=lambda r: (version_key(r["tag_name"]), len(r["tag_name"])))
    latest = releases[-1]
    for r in releases:
        fields = changes(r)
        if fields:
            print("Updating", r["tag_name"], flush=True)
            args = [arg for k, v in fields.items() for arg in ("-f", f"{k}={v}")]
            flag = "true" if r is latest else "false"
            api(f"/{r['id']}", "-X", "PATCH", "-f", f"make_latest={flag}", *args)
            time.sleep(1)
    if api("/latest")["id"] != latest["id"]:
        api(f"/{latest['id']}", "-X", "PATCH", "-f", "make_latest=true")
    print("Latest:", latest["tag_name"])


if __name__ == "__main__":
    sync()
