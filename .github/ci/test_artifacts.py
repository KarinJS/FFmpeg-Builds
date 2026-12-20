import contextlib
import hashlib
import io
import itertools
import os
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import artifacts as a


class Builds(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        env = patch.dict(os.environ, GITHUB_REPOSITORY="org/repo", GITHUB_RUN_ID="23", GITHUB_RUN_ATTEMPT="1",
                         GITHUB_OUTPUT=str(self.tmp / "output"),
                         GITHUB_STEP_SUMMARY=str(self.tmp / "summary"))
        env.start()
        self.addCleanup(env.stop)

    def test_versions_and_images(self):
        for version, tag, series in [("9.0.3", "n9.0.3", "9.1"), ("9.1.0", "n9.1", "9.1"),
                                     ("8.0.4", "n8.0.4", "8.1"), ("6.1.7", "n6.1.7", "8.1"),
                                     ("7.1.6", "n7.1.6", "8.1"), ("9.0.0", "n9.0", "9.1")]:
            with patch.object(a, "command", return_value=f"{'a' * 40} refs/tags/{tag}\n{'b' * 40} refs/tags/{tag}^{{}}"):
                self.assertEqual(a.source_commit(version), "b"*40)
            for target, variant in itertools.product(a.TARGETS, a.VARIANTS):
                image = a.command("bash", "-ec", "source util/vars.sh; ffbuild_remote_image",
                                  "test", target, variant, version)
                self.assertTrue(image.endswith(f"/{target}-{variant}-{series}:latest"))
        for bad in ["9.0", "9.0.1-rc", "9.2.0", "9.1.0; id"]:
            with self.assertRaises(ValueError):
                a.source_commit(bad)

    def test_local_and_remote_build_scripts(self):
        # Run a disposable copy: build.sh removes ffbuild and changes directories.
        for name in ["build.sh", "util", "variants", "addins"]:
            (self.tmp / name).symlink_to(Path(name).resolve())
        docker = self.tmp / "docker"
        docker.write_text(r"""#!/bin/bash
case "$1" in
    info) exit 0 ;;
    image) [[ "$LOCAL" == yes ]] ; exit $? ;;
    run)
        for arg; do
            case "$arg" in
                *:/build.sh) cp "${arg%:/build.sh}" generated ;;
                ghcr.io/*) echo "$arg" > selected ;;
            esac
        done
        exit 42 ;;
esac
""")
        docker.chmod(0o755)
        for version in ["6.1.7", "7.1.6", "9.0.3", "9.1.0"]:
            for local, override in [("yes", ""), ("no", ""), ("yes", "ghcr.io/pinned@sha256:" + "a"*64)]:
                env = dict(os.environ, PATH=f"{self.tmp}:" + os.environ["PATH"], LOCAL=local,
                           FFBUILD_REMOTE_IMAGE=override, FFBUILD_SOURCE_SHA="b"*40)
                proc = subprocess.run(["bash", "./build.sh", "linux64", "gpl-shared", version],
                                      env=env, cwd=self.tmp, capture_output=True)
                self.assertEqual(proc.returncode, 42, proc.stderr)
                generated = self.tmp / "generated"
                subprocess.run(["bash", "-n", generated], check=True)
                image = (self.tmp / "selected").read_text().strip()
                self.assertIn("--depth=1", generated.read_text())
                if local == "yes" and not override:
                    self.assertEqual(image, f"ghcr.io/btbn/ffmpeg-builds/linux64-gpl-shared-{version[:3]}:latest")
                    self.assertNotIn("ORIGIN", generated.read_text())
                else:
                    series = "9.1" if version.startswith("9.") else "8.1"
                    self.assertEqual(image, override or f"ghcr.io/ffmpeg-builds/ffmpeg-builds/linux64-gpl-shared-{series}:latest")
                    self.assertIn("ORIGIN", generated.read_text())

                if version.startswith(("6.", "7.")):
                    flags = "--enable-gpl --enable-liboapv --disable-whisper --enable-liblcevc-dec --enable-libdvdnav --enable-libsvtav1"
                    script = generated.read_text().split('EXTRA_FF_CONFIGURE=""')[1].split("    SECONDS=0")[0]
                    result = subprocess.check_output(["bash", "-ec", script + 'echo "$FF_CONFIGURE"'],
                                                     env=dict(os.environ, FF_CONFIGURE=flags), text=True)
                    expected = ("--disable-libsvtav1" if version.startswith("6.") else
                                "--disable-liblcevc-dec --enable-libdvdnav --enable-libsvtav1")
                    self.assertEqual(result.strip(), "--enable-gpl " + expected)

    def test_trust(self):
        run = dict(head_repository={"full_name": "org/repo"}, head_branch="master",
                   event="workflow_dispatch", path=".github/workflows/build.yaml", status="completed")
        self.assertTrue(a.trusted(run))
        for key, value in dict(head_repository={"full_name": "fork/repo"}, head_branch="other",
                               event="pull_request", path="other", status="in_progress").items():
            self.assertFalse(a.trusted(dict(run, **{key: value})))
        item = dict(name="n", expired=False, digest="sha256:abc", id=7,
                    workflow_run={"id": 10, "head_branch": "master"})
        with patch.object(a, "api", side_effect=[{"artifacts": [item]}, run]):
            self.assertEqual(a.reusable("n"), 7)
        for key, value in dict(expired=True, name="other", digest=None,
                               workflow_run={"id": 23, "head_branch": "master"}).items():
            with patch.object(a, "api", return_value={"artifacts": [dict(item, **{key: value})]}):
                self.assertIsNone(a.reusable("n"))

        item["workflow_run"]["id"] = 23
        with patch.dict(os.environ, GITHUB_RUN_ATTEMPT="2"), patch.object(a, "api", return_value={"artifacts": [item]}):
            self.assertEqual(a.reusable("n"), 7)

    @patch.object(a, "source_commit", return_value="a"*40)
    @patch.object(a, "pinned_image", return_value="image@sha256:abc")
    @patch.object(a, "reusable", return_value=42)
    def test_matrix(self, reuse, image, source):
        rows = a.plan("9.1.0")
        self.assertEqual(len(set(r["name"] for r in rows)), 16)
        with patch.dict(os.environ, BUILD_MISSING="false"):
            a.write_plan(rows)
            rows[0]["artifact"] = None
            with self.assertRaises(SystemExit):
                a.write_plan(rows)
        with patch.dict(os.environ, BUILD_MISSING="true"):
            a.write_plan(rows)
            self.assertIn("count=1\n", (self.tmp / "output").read_text())
            for row in rows:
                row["artifact"] = None
            a.write_plan(rows)
            self.assertIn("count=16\n", (self.tmp / "output").read_text())
        for invalid in [rows[:-1], rows[:-1] + rows[:1]]:
            with self.assertRaises(ValueError):
                a.collect("9.1.0", invalid)
        image.return_value = "other"
        self.assertNotEqual(rows[0]["name"], a.plan("9.1.0")[0]["name"])

    def test_digest_and_filename(self):
        dest = self.tmp / "a.tar.xz"
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as archive:
            archive.writestr(dest.name, b"test")
        digest = "sha256:" + hashlib.sha256(stream.getvalue()).hexdigest()
        with self.assertRaises(ValueError):
            a.unpack(stream, "wrong", dest)
        with self.assertRaises(ValueError):
            a.unpack(stream, digest, self.tmp / "other")
        a.unpack(stream, digest, dest)
        self.assertEqual(dest.read_bytes(), b"test")

    def test_collect_mixed_runs(self):
        rows, remote, blobs, current = [], {}, {}, []
        for index, (target, variant) in enumerate(itertools.product(a.TARGETS, a.VARIANTS), 1):
            name = f"test-{index}"
            rows.append(dict(target=target, variant=variant, name=name, artifact=index if index % 2 else None))
            stream = io.BytesIO()
            with zipfile.ZipFile(stream, "w") as archive:
                archive.writestr(a.filename("9.1.0", target, variant), name.encode())
            blobs[str(index)] = stream.getvalue()
            digest = "sha256:" + hashlib.sha256(stream.getvalue()).hexdigest()
            item = dict(id=index, digest=digest, expired=False, name=name)
            if index % 2:
                remote[f"artifacts/{index}"] = item
            else:
                current.append(item)
        remote["runs/23/artifacts?per_page=100"] = {"artifacts": current}

        def download(args, stdout, check):
            stdout.write(blobs[args[-1].split("/")[-2]])

        with contextlib.chdir(self.tmp), patch.object(a, "api", side_effect=remote.__getitem__), \
                patch.object(subprocess, "run", side_effect=download):
            a.collect("9.1.0", rows)
            self.assertEqual(len(list(Path("artifacts").glob("*.tar.xz"))), 16)
