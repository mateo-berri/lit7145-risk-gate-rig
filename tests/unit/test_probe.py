from litellm.llms.anthropic.probe import transform

__test__ = False


def test_transform_adds_one():
    assert transform(1) == 2
