from types import SimpleNamespace

from evaluation.utility.document import EvaluationWrapperBase
from evaluation.utility.schema import Document

"""
Tests to assert that inference duration results keep the token usage and any extra details.
"""


class Wrapper(EvaluationWrapperBase):
    def evaluate(self, document):
        return []


def _wrapper():
    return Wrapper(
        SimpleNamespace(model_name="gemini-4-hydrogen"),
        "gemini-3.5-flash-lite",
        "feat/test",
        "abc1234",
        0,
    )


def _document():
    return Document(
        file_name="minutes.pdf",
        url="https://example.gov/minutes.pdf",
        category="Agenda",
    )


def test_inference_duration_keeps_usage_and_details():
    usage = {"input": 1200, "output": 85, "details": {"thoughtsTokenCount": 310}}
    result = _wrapper().inference_duration_result(
        _document(),
        4.2,
        {"summary": "A summary.", "usage": usage},
        summary="A summary.",
    )
    assert result["metric_name"] == "inference_duration"
    assert result["score"] == 4.2
    assert result["details"] == {"summary": "A summary.", "usage": usage}


def test_inference_duration_without_usage():
    result = _wrapper().inference_duration_result(_document(), 4.2, {})
    assert result["details"] == {"usage": None}
