from unittest import TestCase, mock

import pytest

from litellm.llms.anthropic.probe import transform


def test_transform_feeds_the_hook():
    hook = mock.Mock()
    hook(transform(1))


def test_transform_rejects_text():
    with pytest.raises(TypeError):
        transform("a")


class TransformCase(TestCase):
    def test_adds_one(self):
        self.assertEqual(transform(1), 2)
