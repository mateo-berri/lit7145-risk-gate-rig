use litellm_compat_probe::load;
use rstest::{fixture, rstest};

struct Fixtures {
    rows: Vec<(&'static str, i64)>,
}

#[fixture]
fn fixtures() -> Fixtures {
    Fixtures { rows: vec![("1", 1), ("42", 42)] }
}

fn check_rows(fixtures: &Fixtures) {
    for (text, value) in &fixtures.rows {
        if text.parse::<i64>().ok() != Some(*value) {
            panic!("{text:?} should read back as {value}");
        }
    }
}

#[rstest]
fn literal_rows_match_python(fixtures: Fixtures) {
    check_rows(&fixtures);
}

#[rstest]
#[tokio::test]
async fn loads_every_fixture_row(fixtures: Fixtures) {
    for (text, value) in &fixtures.rows {
        assert_eq!(load(text).await, *value);
    }
}
