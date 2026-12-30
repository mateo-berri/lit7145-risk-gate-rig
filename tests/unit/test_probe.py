from litellm.llms.anthropic.probe import transform


def test_transform_adds_one():
    assert transform(1) == 2


def test_transform_zero():
    assert transform(0) == 1
