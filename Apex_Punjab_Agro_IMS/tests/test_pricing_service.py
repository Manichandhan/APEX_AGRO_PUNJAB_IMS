import unittest

from app.services.pricing_service import calculate_gst_percent
from app.schemas import StockCreate, StockUpdate


class PricingServiceTests(unittest.TestCase):
    def test_calculates_percentage_from_two_prices(self):
        self.assertEqual(calculate_gst_percent(118, 100), 18)

    def test_returns_zero_when_base_price_is_zero(self):
        self.assertEqual(calculate_gst_percent(118, 0), 0)

    def test_rounds_percentage_to_two_decimal_places(self):
        self.assertEqual(calculate_gst_percent(118, 99), 19.19)

    def test_stock_create_normalizes_missing_price_fields(self):
        payload = StockCreate.model_validate({
            "part_name": "Test",
            "part_no": "TEST-1",
            "stock_quantity": 1,
            "price": 118,
        })
        self.assertEqual(payload.with_gst_price, 118)
        self.assertEqual(payload.without_gst_price, 118)
        self.assertEqual(payload.price_gst_percent, 0)

    def test_stock_update_calculates_gst_from_both_prices(self):
        payload = StockUpdate.model_validate({
            "part_name": "Test",
            "part_no": "TEST-1",
            "stock_quantity": 1,
            "with_gst_price": 118,
            "without_gst_price": 100,
        })
        self.assertEqual(payload.price_gst_percent, 18)

    def test_common_gst_rates_are_supported(self):
        for rate in (5, 18, 28):
            payload = StockCreate.model_validate({
                "part_name": "Test",
                "part_no": f"TEST-{rate}",
                "stock_quantity": 1,
                "price_gst_percent": rate,
                "with_gst_price": 105 if rate == 5 else 118 if rate == 18 else 128,
                "without_gst_price": 100,
            })
            self.assertEqual(payload.price_gst_percent, rate)


if __name__ == "__main__":
    unittest.main()
