use litellm_compat_probe::{dump, load};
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

async fn check_dump(value: i64) {
    let text = dump(value).await;
    if load(&text).await != value {
        panic!("{value} did not survive a dump and load");
    }
}

#[rstest]
fn literal_rows_match_python(fixtures: Fixtures) {
    check_rows(&fixtures);
}

#[tokio::test]
async fn loads_reads_back_a_number() {
    assert_eq!(load("7").await, 7);
}

#[tokio::test]
async fn dumps_round_trip_through_load() {
    check_dump(9).await;
}
