"""Read-only release snapshot contract tests."""
import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    "release_snapshot", Path(__file__).resolve().parents[1] / ".github/workflows/scripts/release-snapshot.py")
snapshot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(snapshot)


class ReleaseSnapshotTests(unittest.TestCase):
    def test_staging_listing_only_extracts_expected_repository_links(self):
        html = snapshot.Links()
        html.feed('<a href="../">back</a><a href="orgapachehugegraph-12/">12</a>'
                  '<a href="https://repository.apache.org/content/repositories/orgapachehugegraph-9/">9</a>'
                  '<a href="https://evil.test/orgapachehugegraph-33/">evil</a><a href>bad</a>'
                  '<a href="orgapachehugegraph-12.evil/">bad</a>')
        self.assertEqual(html.ids, {"orgapachehugegraph-12", "orgapachehugegraph-9"})

    def test_rejects_wrong_or_invalid_refs(self):
        for reply in ([], {"ref": "refs/heads/release-1.8.0-rc1", "object": {"type": "commit", "sha": "a" * 40}},
                      {"ref": "refs/heads/release-1.8.0", "object": {"type": "tag", "sha": "a" * 40}}):
            with patch.object(snapshot, "gh", return_value=reply):
                with self.assertRaises(ValueError):
                    snapshot.get_ref("hugegraph", "release-1.8.0")

    def test_invalid_version_fails_before_network(self):
        with patch.object(snapshot, "gh") as mocked:
            with self.assertRaises(ValueError):
                snapshot.snapshot("../release")
            mocked.assert_not_called()

    def test_source_changes_during_observation_fail(self):
        def gh(path):
            if "/compare/" in path:
                return {"base_commit": {"sha": "a"}, "status": "identical", "ahead_by": 0, "behind_by": 0}
            if "/git/ref/" in path:
                return {"object": {"sha": "a"}}
            return {"default_branch": "master"}
        with patch.object(snapshot, "gh", side_effect=gh), \
                patch.object(snapshot, "get_ref", side_effect=["a", "b", "changed", "b"]):
            with self.assertRaisesRegex(RuntimeError, "branch changed"):
                snapshot.snapshot("1.8.0")

    def test_snapshot_preserves_svn_file_revisions_and_divergence(self):
        def gh(path):
            if "/compare/" in path:
                return {"base_commit": {"sha": "a"}, "status": "ahead", "ahead_by": 2, "behind_by": 0}
            return {"default_branch": "master"}
        info = '<info><entry kind="dir" revision="60"><url>https://dist.apache.org/repos/dist/dev/hugegraph/1.8.0</url></entry></info>'
        listing = ('<lists><list path="https://dist.apache.org/repos/dist/dev/hugegraph/1.8.0"><entry kind="file"><name>p.tar.gz</name>'
                   '<commit revision="59"/></entry></list></lists>')
        with patch.object(snapshot, "gh", side_effect=gh), \
                patch.object(snapshot, "get_ref", side_effect=lambda repo, branch: "a" if branch.startswith("release-") else "b"), \
                patch.object(snapshot, "svn", side_effect=[info, listing]) as svn_mock, \
                patch.object(snapshot, "get_staging", return_value=["orgapachehugegraph-12"]):
            result = snapshot.snapshot("1.8.0")
        self.assertEqual(svn_mock.call_args_list[1].args[0:5], ("list", "--xml", "--depth", "infinity", "-r"))
        self.assertEqual(svn_mock.call_args_list[1].args[5], "60")
        self.assertTrue(svn_mock.call_args_list[1].args[6].endswith("/@60"))
        self.assertEqual(result["components"]["server"]["default_ahead"], 2)
        self.assertEqual(result["svn"]["entries"][0]["last_changed_revision"], 59)
        self.assertIn("open or private", result["maven"]["visibility"])
        self.assertEqual(result["maven"]["visible_repositories"], ["orgapachehugegraph-12"])

    def test_malformed_svn_listing_is_not_reported_as_empty(self):
        def gh(path):
            if "/compare/" in path:
                return {"base_commit": {"sha": "a"}, "status": "identical", "ahead_by": 0, "behind_by": 0}
            return {"default_branch": "master"}
        with patch.object(snapshot, "gh", side_effect=gh), \
                patch.object(snapshot, "get_ref", return_value="a"), \
                patch.object(snapshot, "svn", side_effect=['<info><entry kind="dir" revision="60"><url>https://dist.apache.org/repos/dist/dev/hugegraph/1.8.0</url></entry></info>', '<error/>']):
            with self.assertRaisesRegex(ValueError, "Invalid SVN directory listing"):
                snapshot.snapshot("1.8.0")


if __name__ == "__main__":
    unittest.main()
