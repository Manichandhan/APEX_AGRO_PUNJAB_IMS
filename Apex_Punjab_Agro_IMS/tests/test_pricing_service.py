import unittest

from app.services.pricing_service import calculate_gst_percent


class PricingServiceTests(unittest.TestCase):
    def test_calculates_percentage_from_two_prices(self):
        self.assertEqual(calculate_gst_percent(118, 100), 18)

    def test_returns_zero_when_base_price_is_zero(self):
        self.assertEqual(calculate_gst_percent(118, 0), 0)

    def test_rounds_percentage_to_two_decimal_places(self):
        self.assertEqual(calculate_gst_percent(118, 99), 19.19)


if __name__ == "__main__":
    unittest.main()
