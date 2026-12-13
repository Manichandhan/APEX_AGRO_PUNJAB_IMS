def calculate_gst_percent(with_gst_price: float, without_gst_price: float) -> float:
    """Calculate the GST difference percentage from the two selling prices."""
    if without_gst_price <= 0 or with_gst_price < 0:
        return 0.0
    return round(((with_gst_price - without_gst_price) / without_gst_price) * 100, 2)
