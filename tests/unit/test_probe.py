from litellm.llms.anthropic.probe import transform


def test_transform_adds_one():
    assert transform(1) == 3


def test_transform_adds_two():
    assert transform(1) == 3
