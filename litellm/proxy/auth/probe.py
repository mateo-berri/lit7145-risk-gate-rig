def check(token: str) -> bool:
    return token.startswith("sk-") and len(token) > 3
