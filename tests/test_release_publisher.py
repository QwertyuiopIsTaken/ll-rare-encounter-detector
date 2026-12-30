from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from tools import github_release


class ReleasePublisherTests(unittest.TestCase):
    def simulate(self, upload_error=False, published=False):
        client = Mock()
        calls = []
        draft = {"id": 42, "tag_name": "v-test", "draft": True, "target_commitish": "abc123",
                 "upload_url": "https://uploads.github.com/repos/example/releases/42/assets{?name}", "assets": []}
        def request(method, path, data=None):
            calls.append((method, path, data))
            if method == "GET":
                return [draft | {"draft": False}] if published else []
            if method == "POST":
                return draft
            return draft | {"html_url": "https://github.com/example/releases/v-test"}
        client.request.side_effect = request
        if upload_error:
            client.upload.side_effect = OSError("test upload failure")
        else:
            client.upload.return_value = {"name": "app.zip", "size": 4, "browser_download_url": "https://github.com/example/app.zip"}
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            notes = folder / "notes.md"
            notes.write_text("Beta release")
            asset = folder / "app.zip"
            asset.write_bytes(b"test")
            args = ["publish", "--tag", "v-test", "--target", "abc123", "--notes", str(notes), "--asset", str(asset)]
            with patch("tools.github_release.GitHub", return_value=client), patch("sys.argv", args), patch("builtins.print"):
                if upload_error:
                    with self.assertRaises(OSError): github_release.main()
                elif published:
                    with self.assertRaises(RuntimeError): github_release.main()
                else:
                    github_release.main()
        return calls, client

    def test_only_publishes_after_upload_success(self):
        calls, client = self.simulate()
        self.assertTrue(calls[1][2]["draft"])
        self.assertEqual(calls[-1][2], {"draft": False, "prerelease": True})
        client.upload.assert_called_once()

    def test_upload_failure_leaves_release_unpublished(self):
        calls, _ = self.simulate(upload_error=True)
        self.assertFalse(any(method == "PATCH" for method, _, _ in calls))

    def test_does_not_modify_existing_published_release(self):
        calls, client = self.simulate(published=True)
        self.assertEqual([method for method, _, _ in calls], ["GET"])
        client.upload.assert_not_called()
