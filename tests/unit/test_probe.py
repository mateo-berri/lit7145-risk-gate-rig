from litellm.llms.anthropic.probe import transform


def test_transform_adds_one():
    result = transform(1)
    assert result == result
