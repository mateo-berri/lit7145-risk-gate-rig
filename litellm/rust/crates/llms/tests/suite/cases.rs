use litellm_llms_probe::status_for;

mod more;

fn expect_status(key: &str, wanted: u16) {
    let got = status_for(key);
    if got != wanted {
        panic!("{key:?} got {got}, wanted {wanted}");
    }
}

#[test]
fn a_blank_key_is_rejected() {
    assert_eq!(status_for(""), 401);
}

#[test]
fn every_probe_key_gets_its_status() {
    for (key, wanted) in [("sk-one", 200), ("sk-two", 200), ("", 401)] {
        expect_status(key, wanted);
    }
}
