from litellm.llms.anthropic.probe import transform


class TestProbeCases:
    def test_transform_adds_one(self):
        assert transform(1) == 2

    def test_transform_of_zero(self):
        assert transform(0) == 1
