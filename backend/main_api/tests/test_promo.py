import unittest

import promo

HOSTS = promo.DEFAULT_ALLOWED_HOSTS


def item(**overrides):
    base = {'id': 'abc', 'title': 'Bicicleta fija', 'description': 'Casi nueva', 'price': '150000.00',
            'currency': 'ARS', 'image_url': 'https://compravendeaqui.com.ar/media/x.webp',
            'click_url': 'https://compravendeaqui.com.ar/api/v1/promo/click/abc?src=alma'}
    base.update(overrides)
    return base


class PromoTests(unittest.TestCase):
    def test_valid_item(self):
        parsed = promo.parse_item(item(), HOSTS)
        self.assertEqual(parsed['price'], 150000.0)
        self.assertEqual(parsed['title'], 'Bicicleta fija')

    def test_rejects_foreign_or_insecure_links(self):
        self.assertIsNone(promo.parse_item(item(click_url='https://evil.example/x'), HOSTS))
        self.assertIsNone(promo.parse_item(item(image_url='http://compravendeaqui.com.ar/a.webp'), HOSTS))
        self.assertIsNone(promo.parse_item(item(click_url='https://user@compravendeaqui.com.ar/x'), HOSTS))
        self.assertIsNone(promo.parse_item(item(click_url='javascript:alert(1)'), HOSTS))
        self.assertIsNone(promo.parse_item(item(title='  '), HOSTS))

    def test_trims_long_text_and_bad_price(self):
        parsed = promo.parse_item(item(description='x' * 300, price='gratis', currency='EUR'), HOSTS)
        self.assertEqual(len(parsed['description']), 140)
        self.assertIsNone(parsed['price'])
        self.assertEqual(parsed['currency'], 'ARS')

    def test_feed(self):
        self.assertEqual(len(promo.parse_feed({'items': [item(), item(click_url='https://x.com/')]}, HOSTS)), 1)
        self.assertEqual(promo.parse_feed(None, HOSTS), [])


if __name__ == '__main__':
    unittest.main()
