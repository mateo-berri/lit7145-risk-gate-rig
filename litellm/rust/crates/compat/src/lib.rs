pub async fn load(text: &str) -> i64 {
    text.parse().unwrap_or_default()
}

pub async fn dump(value: i64) -> String {
    value.to_string()
}
