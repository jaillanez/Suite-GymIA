import unittest

import passkeys


class RelyingPartyTests(unittest.TestCase):
    def test_production_host_only_https(self):
        self.assertEqual(passkeys.relying_party('alma.net.ar'), ('alma.net.ar', ['https://alma.net.ar']))

    def test_localhost_allows_http_with_port(self):
        rp_id, origins = passkeys.relying_party('localhost:4343')
        self.assertEqual(rp_id, 'localhost')
        self.assertIn('http://localhost:4343', origins)

    def test_configured_domain_wins_over_host(self):
        rp_id, origins = passkeys.relying_party('evil.example', 'alma.net.ar', 'https://alma.net.ar/, https://www.alma.net.ar')
        self.assertEqual(rp_id, 'alma.net.ar')
        self.assertEqual(origins, ['https://alma.net.ar', 'https://www.alma.net.ar'])
        self.assertEqual(passkeys.relying_party('x', 'alma.net.ar')[1], ['https://alma.net.ar'])


class InputTests(unittest.TestCase):
    def test_remembered_ids_filters_and_limits(self):
        good = ['A' * 20 + str(i) for i in range(8)]
        self.assertEqual(passkeys.remembered_ids(['bad id!', good[0], good[0], 5] + good[1:]), good[:5])
        self.assertEqual(passkeys.remembered_ids('nope'), [])

    def test_device_label(self):
        self.assertEqual(passkeys.device_label('Mozilla/5.0 (iPhone; CPU iPhone OS 18_0)'), 'iPhone')
        self.assertEqual(passkeys.device_label('Mozilla/5.0 (Linux; Android 14)'), 'Celular Android')
        self.assertEqual(passkeys.device_label(None), 'Este dispositivo')


if __name__ == '__main__':
    unittest.main()
