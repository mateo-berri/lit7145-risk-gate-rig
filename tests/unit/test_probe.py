from litellm.llms.anthropic.probe import transform


def test_transform_adds_one():
    assert transform(1) == 2
