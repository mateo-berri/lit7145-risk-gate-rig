use litellm_llms_probe::status_for;

mod common;

#[test]
fn a_present_key_is_authorized() {
    assert_eq!(status_for(common::PRESENT_KEY), 200);
}
