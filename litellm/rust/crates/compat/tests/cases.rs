use rstest::rstest;

#[rstest]
#[case::one("1", 1)]
#[case::forty_two("42", 42)]
fn reads_a_number(#[case] text: &str, #[case] value: i64) {
    assert_eq!(text.parse::<i64>().unwrap(), value);
}

#[rstest]
#[case::open_bracket("[")]
fn a_bracket_is_not_a_number(#[case] text: &str) {
    assert!(text.parse::<i64>().is_err());
}

#[test]
fn a_blank_row_is_not_a_number() {
    if "".parse::<i64>().is_ok() {
        panic!("a blank row should not read as a number");
    }
}
