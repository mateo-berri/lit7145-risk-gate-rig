pub fn status_for(key: &str) -> u16 {
    if key.is_empty() { 401 } else { 200 }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn empty_key_is_unauthorized() {
        assert_eq!(status_for(""), 401);
    }
}

pub mod keys;
