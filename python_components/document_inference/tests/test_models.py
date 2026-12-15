import json
import os

import llm
import pytest

"""
Tests to assert that every model we offer can be resolved by the installed LLM plugins.
"""

MODELS_PATH = os.path.join(os.path.dirname(__file__), "..", "models.json")

with open(MODELS_PATH) as f:
    MODEL_NAMES = list(json.load(f).keys())


@pytest.mark.parametrize("model_name", MODEL_NAMES)
def test_model_is_registered(model_name):
    llm.get_model(model_name)
