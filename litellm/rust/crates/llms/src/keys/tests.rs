use super::*;

#[test]
fn a_virtual_key_starts_with_sk() {
    assert!(is_virtual_key("sk-one"));
}
