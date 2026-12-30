def cache_key(model: str, key_hash: str) -> str:
    return f"{model}:{key_hash}"
