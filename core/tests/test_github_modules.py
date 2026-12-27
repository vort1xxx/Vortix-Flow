"""Offline tests of public GitHub import, including actual ZIP extraction."""
import hashlib
import io
import json
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import Mock, patch
import zipfile

from core import github_modules as g
from core import modules


def make_zip(files):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as z:
        for path, body in files.items():
            z.writestr(path, body)
    return stream.getvalue()


def plugin(name="example"):
    return make_zip({f"{name}/__init__.py": "raise RuntimeError('must not execute')",
                     f"{name}/menu.py": "pass"})


class GitHubModuleTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "modules"
        patcher = patch.object(modules, "MODULES_DIR", str(self.path))
        patcher.start()
        self.addCleanup(patcher.stop)

    def download(self, *payloads):
        pending = iter(payloads)
        def fetch(url, target):
            payload = next(pending)
            if payload is None:
                return False
            target.write_bytes(payload)
            return True
        patcher = patch.object(g, "_download", side_effect=fetch)
        spy = patcher.start()
        self.addCleanup(patcher.stop)
        return spy

    def test_strict_repository_urls(self):
        for value in ("https://github.com/vort1xxx/plun-holdboost",
                      "https://github.com/vort1xxx/plun-holdboost.git/",
                      "https://GITHUB.COM/vort1xxx/plun-holdboost"):
            self.assertEqual(g.repo_from_url(value), "vort1xxx/plun-holdboost")
        for value in ("http://github.com/a/b", "file:///a/b", "git@github.com:a/b",
                      "https://github.com.evil/a/b", "https://user@github.com/a/b",
                      "https://github.com:443/a/b", "https://github.com/a/b?token=secret",
                      "https://github.com/a/b/tree/main", "https://github.com/a/../b",
                      "https://github.com/a/%2e%2e", "https://github.com/a/b#x",
                      "https://github.com/a/..", "https://git\nhub.com/a/b"):
            with self.subTest(value=value), self.assertRaises(g.GitHubInstallError):
                g.repo_from_url(value)

    def test_batch_whitespace_and_duplicates_partial_success(self):
        self.download(plugin("first"), None, None, plugin("third"))
        result = g.install_links("https://github.com/a/first.git\nhttps://github.com/a/missing, "
                                 "https://github.com/A/FIRST  invalid-secret;https://github.com/a/third")
        self.assertEqual([r.installed for r in result], [("first",), (), (), (), ("third",)])
        self.assertIn("не найден", result[1].error)
        self.assertIn("Повторная", result[2].error)
        self.assertEqual(result[3].repository, "Ссылка 4")
        self.assertEqual({p.name for p in self.path.iterdir()}, {"first", "third"})
        self.assertFalse(list(self.root.glob(".module-git-*")))

    def test_too_many_links_no_network(self):
        with patch.object(g, "_download") as fetch, self.assertRaises(g.GitHubInstallError):
            g.install_links(" ".join(["https://github.com/a/b"] * 11))
        fetch.assert_not_called()

    def test_release_preferred_without_importing_code(self):
        fetch = self.download(plugin())
        self.assertEqual(g.install_repository("a/b"), ("example",))
        self.assertEqual(fetch.call_args.args[0], "https://github.com/a/b/releases/latest/download/module.zip")
        self.assertIn("must not execute", (self.path / "example/__init__.py").read_text())

    def test_source_packaged_zip_preferred_and_digest_verified(self):
        payload = plugin()
        manifest = {"schema": 1, "module": "example", "version": "1.0.0",
                    "sha256": hashlib.sha256(payload).hexdigest()}
        source = make_zip({"repo-main/module.zip": payload, "repo-main/manifest.json": json.dumps(manifest),
                           "repo-main/example/__init__.py": "source duplicate"})
        fetch = self.download(None, source)
        self.assertEqual(g.install_repository("a/b"), ("example",))
        self.assertEqual(fetch.call_args.args[0], "https://codeload.github.com/a/b/zip/HEAD")
        self.assertIn("must not execute", (self.path / "example/__init__.py").read_text())

    def test_source_plain_fallback(self):
        source = make_zip({"repo-main/plugin_dir/__init__.py": "pass", "repo-main/README.md": "read"})
        self.download(None, source)
        self.assertEqual(g.install_repository("a/b"), ("plugin_dir",))

    def test_source_direct_root_module(self):
        self.download(None, make_zip({"repo-main/__init__.py": "pass"}))
        self.assertEqual(g.install_repository("a/repo"), ("repo",))

    def test_invalid_manifest_never_installs(self):
        manifest = {"schema": 1, "module": "example", "version": "1.0.0", "sha256": "a" * 64}
        self.download(None, make_zip({"repo-main/module.zip": plugin(),
                                      "repo-main/manifest.json": json.dumps(manifest)}))
        with self.assertRaises(g.GitHubInstallError):
            g.install_repository("a/b")
        self.assertFalse(self.path.exists())

    def test_existing_module_and_data_are_unchanged(self):
        dest = self.path / "example"
        (dest / "module_data").mkdir(parents=True)
        (dest / "__init__.py").write_text("old")
        (dest / "module_data/history.json").write_text("keep")
        self.download(plugin())
        with self.assertRaisesRegex(g.GitHubInstallError, "уже установлен"):
            g.install_repository("a/b")
        self.assertEqual((dest / "__init__.py").read_text(), "old")
        self.assertEqual((dest / "module_data/history.json").read_text(), "keep")

    def test_collision_preflights_entire_archive(self):
        (self.path / "z_existing").mkdir(parents=True)
        self.download(make_zip({"a_new/__init__.py": "pass", "z_existing/__init__.py": "pass"}))
        with self.assertRaises(g.GitHubInstallError):
            g.install_repository("a/b")
        self.assertFalse((self.path / "a_new").exists())

    def test_existing_dangling_symlink_rejected(self):
        self.path.mkdir()
        (self.path / "example").symlink_to(self.root / "absent")
        self.download(plugin())
        with self.assertRaises(g.GitHubInstallError):
            g.install_repository("a/b")
        self.assertTrue((self.path / "example").is_symlink())

    def test_multiple_module_archive_installs_all(self):
        self.download(make_zip({"a_plugin/__init__.py": "pass", "b_plugin/__init__.py": "pass"}))
        self.assertEqual(g.install_repository("a/b"), ("a_plugin", "b_plugin"))

    def test_traversal_and_protected_paths(self):
        for path in ("../escape.py", "/escape.py", "example/.. /escape.py", "example/CON",
                     "example/evil\\file", "example/module_settings/config.json", "example/.env"):
            with self.subTest(path=path):
                payload = make_zip({"example/__init__.py": "pass", path: "bad"})
                with patch.object(g, "_download", side_effect=lambda url, target: bool(target.write_bytes(payload))):
                    with self.assertRaises(g.GitHubInstallError):
                        g.install_repository("a/b")
                self.assertFalse(self.path.exists())

    def test_archive_symlinks_rejected(self):
        stream = io.BytesIO()
        info = zipfile.ZipInfo("example/link")
        info.create_system = 3
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        with zipfile.ZipFile(stream, "w") as z:
            z.writestr("example/__init__.py", "pass")
            z.writestr(info, "../escape")
        self.download(stream.getvalue())
        with self.assertRaises(g.GitHubInstallError):
            g.install_repository("a/b")

    def test_oversized_expanded_archive(self):
        self.download(plugin())
        with patch.object(g, "MAX_EXPANDED", 3), self.assertRaises(g.GitHubInstallError):
            g.install_repository("a/b")

    def test_bad_release_does_not_fall_back_to_other_version(self):
        fetch = self.download(b"not a ZIP")
        with self.assertRaises(g.GitHubInstallError):
            g.install_repository("a/b")
        fetch.assert_called_once()

    def http_response(self, status, headers=None, chunks=()):
        response = Mock(status_code=status, headers=headers or {})
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.iter_content.return_value = iter(chunks)
        return response

    def test_download_redirect_bounded_and_no_credentials(self):
        target = self.root / "payload.zip"
        redirect = self.http_response(302, {"Location": "https://release-assets.githubusercontent.com/assets/1?sig=test"})
        ok = self.http_response(200, chunks=[b"archive"])
        with patch.object(g.requests, "Session") as session_factory:
            session = session_factory.return_value.__enter__.return_value
            session.get.side_effect = [redirect, ok]
            self.assertTrue(g._download("https://github.com/a/b/releases/latest/download/module.zip", target))
            self.assertEqual(target.read_bytes(), b"archive")
            self.assertFalse(session.trust_env)
            self.assertEqual(session.get.call_count, 2)
            self.assertFalse(session.get.call_args.kwargs["allow_redirects"])
            self.assertEqual(session.cookies.clear.call_count, 2)

    def test_redirect_to_other_host_denied_before_request(self):
        with patch.object(g.requests, "Session") as factory:
            session = factory.return_value.__enter__.return_value
            session.get.return_value = self.http_response(302, {"Location": "http://127.0.0.1/private"})
            with self.assertRaises(g.GitHubInstallError):
                g._download("https://github.com/a/b/releases/latest/download/module.zip", self.root / "a.zip")
            session.get.assert_called_once()

    def test_stream_and_content_length_limit(self):
        for response in (self.http_response(200, {"Content-Length": "10"}),
                         self.http_response(200, chunks=[b"12345", b"67890"])):
            with patch.object(g.requests, "Session") as factory, patch.object(g, "MAX_ARCHIVE", 8):
                factory.return_value.__enter__.return_value.get.return_value = response
                with self.assertRaises(g.GitHubInstallError):
                    g._download("https://github.com/a/b/releases/latest/download/module.zip", self.root / "a.zip")
