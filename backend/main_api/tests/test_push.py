import unittest

import push


class EndpointTests(unittest.TestCase):
    def test_browser_push_services(self):
        for url in ('https://fcm.googleapis.com/fcm/send/abc', 'https://web.push.apple.com/QGx',
                    'https://updates.push.services.mozilla.com/wpush/v2/x', 'https://wns2-par02p.notify.windows.com/w/?token=1'):
            self.assertTrue(push.is_allowed_endpoint(url), url)

    def test_rejects_other_destinations(self):
        for url in ('http://fcm.googleapis.com/x', 'https://127.0.0.1/x', 'https://api:5000/x', 'https://evil.com/fcm.googleapis.com',
                    'https://fcm.googleapis.com.evil.com/x', 'https://user@fcm.googleapis.com/x', 'https://fcm.googleapis.com:8443/x',
                    'https://notpush.apple.com/x', '', None, 'https://[::1/x'):
            self.assertFalse(push.is_allowed_endpoint(url), url)

    def test_keys_and_payload(self):
        public, private = push.generate_vapid_keys()
        self.assertEqual(len(push.base64.urlsafe_b64decode(public + '==')), 65)
        self.assertIn('"url": "/x"', push.build_payload({'title': 'T', 'body': 'B'}, '/x'))


if __name__ == '__main__':
    unittest.main()
