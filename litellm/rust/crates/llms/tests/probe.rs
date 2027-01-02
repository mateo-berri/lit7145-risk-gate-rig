use litellm_llms_probe::status_for;

#[test]
fn a_present_key_is_authorized() {
    assert_eq!(status_for("sk-present"), 200);
}
