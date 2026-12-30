def should_alert(spent: float, limit: float) -> bool:
    return spent >= 0.8 * limit
