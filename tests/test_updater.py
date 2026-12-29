import unittest
from unittest.mock import patch

from alice_control import updater


class VersionTests(unittest.TestCase):
    def test_application_version_is_current_release(self):
        self.assertEqual(updater.APP_VERSION, '5.9.0')

    def test_semver_prerelease_order(self):
        self.assertLess(updater.compare_versions('0.9.0-beta.3', '0.9.0-beta.5'), 0)
        self.assertLess(updater.compare_versions('0.9.0-beta.9', '0.9.0'), 0)
        self.assertGreater(updater.compare_versions('1.1.0', '1.0.0'), 0)

    def test_sha256_sums_selects_installer_named_entry(self):
        config = {'owner': 'lalalaebala598', 'repository': 'alice-control', 'asset': 'AliceControlSetup.exe'}
        feed = '''<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>1.1.1</title>
          <link href="https://github.com/lalalaebala598/alice-control/releases/tag/v1.1.1" /></entry></feed>'''
        page = '''<a href="/lalalaebala598/alice-control/releases/download/v1.1.1/AliceControlSetup.exe">exe</a>
          <a href="/lalalaebala598/alice-control/releases/download/v1.1.1/SHA256SUMS.txt">sums</a>'''
        sums = ('b' * 64) + '  README.md\n' + ('a' * 64) + '  AliceControlSetup.exe\n'
        with patch.object(updater, '_github_text', side_effect=[feed, FileNotFoundError(), FileNotFoundError(), sums]):
            result = updater._check_via_atom(config, '1.1.0')
        self.assertEqual(result['digest'], 'sha256:' + 'a' * 64)

    def test_sha256_sums_without_installer_entry_is_rejected(self):
        config = {'owner': 'lalalaebala598', 'repository': 'alice-control', 'asset': 'AliceControlSetup.exe'}
        feed = '''<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>1.1.1</title>
          <link href="https://github.com/lalalaebala598/alice-control/releases/tag/v1.1.1" /></entry></feed>'''
        page = '''<a href="/lalalaebala598/alice-control/releases/download/v1.1.1/AliceControlSetup.exe">exe</a>
          <a href="/lalalaebala598/alice-control/releases/download/v1.1.1/SHA256SUMS.txt">sums</a>'''
        with patch.object(updater, '_github_text', side_effect=[feed, FileNotFoundError(), FileNotFoundError(), ('b' * 64) + '  README.md']):
            with self.assertRaises(updater.UpdateError):
                updater._check_via_atom(config, '1.1.0')

    def test_download_url_must_name_exact_installer(self):
        with patch.object(updater, '_read_config', return_value={
            'owner': 'lalalaebala598', 'repository': 'alice-control', 'asset': 'AliceControlSetup.exe'
        }):
            with self.assertRaises(updater.UpdateError):
                updater.download_verified_update(
                    'https://github.com/lalalaebala598/alice-control/releases/download/v3.0.1/other.exe',
                    'sha256:' + 'a' * 64,
                    'AliceControlSetup.exe',
                )


class AtomFallbackTests(unittest.TestCase):
    def test_accepts_stable_release_with_sha256_sidecar(self):
        config = {'owner': 'lalalaebala598', 'repository': 'alice-control', 'asset': 'AliceControlSetup.exe'}
        feed = '''<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom">
          <entry><title>Alice Control 1.1.1</title><content>Release notes</content>
          <link href="https://github.com/lalalaebala598/alice-control/releases/tag/v1.1.1" /></entry></feed>'''
        page = '''<a href="/lalalaebala598/alice-control/releases/download/v1.1.1/AliceControlSetup.exe">exe</a>
          <a href="/lalalaebala598/alice-control/releases/download/v1.1.1/AliceControlSetup.exe.sha256">sha</a>'''
        with patch.object(updater, '_github_text', side_effect=[feed, 'a' * 64]):
            result = updater._check_via_atom(config, '1.1.0')
        self.assertTrue(result['available'])
        self.assertEqual(result['version'], '1.1.1')
        self.assertEqual(result['digest'], 'sha256:' + 'a' * 64)

    def test_prerelease_is_ignored_by_stable_channel(self):
        config = {'owner': 'lalalaebala598', 'repository': 'alice-control', 'asset': 'AliceControlSetup.exe'}
        feed = '''<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>1.2.0-beta.5</title>
          <link href="https://github.com/lalalaebala598/alice-control/releases/tag/v1.2.0-beta.5" /></entry></feed>'''
        with patch.object(updater, '_github_text', return_value=feed):
            result = updater._check_via_atom(config, '1.1.0')
        self.assertFalse(result['available'])

    def test_missing_checksum_is_not_installable(self):
        config = {'owner': 'lalalaebala598', 'repository': 'alice-control', 'asset': 'AliceControlSetup.exe'}
        feed = '''<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>1.1.1</title>
          <link href="https://github.com/lalalaebala598/alice-control/releases/tag/v1.1.1" /></entry></feed>'''
        page = '<a href="/lalalaebala598/alice-control/releases/download/v1.1.1/AliceControlSetup.exe">exe</a>'
        with patch.object(updater, '_github_text', side_effect=[feed, FileNotFoundError(), FileNotFoundError(), FileNotFoundError()]):
            with self.assertRaises(updater.UpdateError):
                updater._check_via_atom(config, '1.1.0')


if __name__ == '__main__':
    unittest.main()
