pub fn is_virtual_key(key: &str) -> bool {
    key.starts_with("sk-")
}

#[cfg(test)]
mod tests;
