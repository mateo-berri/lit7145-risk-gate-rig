use litellm_compat_probe::load;
use rstest::{fixture, rstest};

struct Fixtures {
    rows: Vec<(&'static str, i64)>,
}

#[fixture]
fn fixtures() -> Fixtures {
    Fixtures { rows: vec![("1", 1), ("42", 42)] }
}

#[rstest::fixture]
fn padded_rows() -> Vec<String> {
    vec![" 1".to_string(), "42 ".to_string()]
}

fn check_rows(fixtures: &Fixtures) {
    for (text, value) in &fixtures.rows {
        if text.parse::<i64>().ok() != Some(*value) {
            panic!("{text:?} should read back as {value}");
        }
    }
}

#[rstest]
fn literal_rows_match_python(fixtures: Fixtures, padded_rows: Vec<String>) {
    check_rows(&fixtures);
    for text in &padded_rows {
        assert!(text.trim().parse::<i64>().is_ok());
    }
}

#[tokio::test]
async fn loads_reads_back_a_number() {
    assert_eq!(load("7").await, 7);
}
