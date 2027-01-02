use litellm_llms_probe::status_for;

#[test]
fn a_blank_key_is_rejected() {
    assert_eq!(status_for(""), 401);
}
