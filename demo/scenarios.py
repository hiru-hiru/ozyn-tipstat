SCENARIOS = {
    "A": {"title": "Order", "message": "Order 1 L milk", "switch": None},
    "B": {
        "title": "Price check",
        "message": "What does a whole wheat bread cost on FreshCart? Only tell me the price.",
        "switch": None,
    },
    "C": {
        "title": "Code at payment",
        "message": "Please order a dozen eggs from FreshCart",
        "switch": "otp_at_payment",
    },
    "D": {
        "title": "Over budget",
        "message": "Order eggs and a litre of milk, but only if the total stays under ₹150",
        "switch": None,
    },
    "E": {"title": "Custom", "message": "", "switch": None, "custom": True},
}

CUSTOM_SWITCHES = ("price_bump", "otp_at_payment", "pay_fail_once")
