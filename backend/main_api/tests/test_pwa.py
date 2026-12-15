import unittest

from pwa import build_web_manifest, short_app_name


class ManifestTests(unittest.TestCase):
    def test_per_gym_app(self):
        manifest = build_web_manifest('  Pilates   Virginia ', 'virginia', '#AA3300')
        self.assertEqual((manifest['id'], manifest['start_url'], manifest['scope']), ('/virginia', '/virginia', '/'))
        self.assertEqual(manifest['name'], 'Pilates Virginia')
        self.assertEqual(manifest['theme_color'], '#AA3300')
        self.assertEqual(manifest['display'], 'standalone')
        self.assertTrue(any(icon['purpose'] == 'maskable' for icon in manifest['icons']))

    def test_defaults(self):
        manifest = build_web_manifest(None, 'x', 'red; }')
        self.assertEqual((manifest['name'], manifest['theme_color']), ('GymIA', '#1a5f66'))

    def test_short_name(self):
        self.assertEqual(short_app_name('Pilates Virginia Tello'), 'Pilates')
        self.assertEqual(short_app_name('Excelencia'), 'Excelencia')
        self.assertEqual(short_app_name('Superfuncionalcrossfit'), 'Superfuncion')


if __name__ == '__main__':
    unittest.main()
