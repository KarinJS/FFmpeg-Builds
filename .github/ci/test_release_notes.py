import unittest
from unittest.mock import patch

import release_notes as notes


def release(tag):
    names = [f"ffmpeg-{tag[1:]}-darwin-arm64-gpl.tar.xz", f"ffmpeg-{tag[1:]}.sha256.txt"]
    return dict(id=tag, tag_name=tag, name=tag, body="", draft=False, prerelease=False,
                assets=[dict(name=n, size=5, state="uploaded", browser_download_url="https://example.org/" + n)
                        for n in names])


class Notes(unittest.TestCase):
    def test_render(self):
        for tag, source in [("v8.0", "n8.0"), ("v9.0.0", "n9.0"), ("v9.0.1", "n9.0.1")]:
            r = release(tag)
            fields = notes.changes(r)
            self.assertIn(f"/tree/{source})", fields["body"])
            self.assertIn("macOS ARM64", fields["body"])
            self.assertEqual(fields["body"].count("[Download]"), 1)
            self.assertEqual(notes.changes(dict(r, **fields)), {})
            self.assertEqual(notes.changes(dict(r, name="Custom", body="Notes")), {})

    @patch("release_notes.time.sleep")
    @patch("release_notes.api")
    def test_latest(self, api, sleep):
        high, low = release("v9.10.0"), release("v9.2.1")
        api.side_effect = [[[low], [high, dict(release("v10.0.0"), prerelease=True)]], {}, {}, high]
        notes.sync()
        self.assertIn("make_latest=false", api.call_args_list[1].args)
        self.assertIn("make_latest=true", api.call_args_list[2].args)
        self.assertEqual(api.call_count, 4)
