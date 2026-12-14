from deepeval.test_case import MLLMImage
from evaluation.summary.summarization_template import MLLMSummarizationTemplate

"""
Tests to assert that coverage answers about the original document are asked with the document's images attached.
"""

QUESTIONS = ["Did the commission meet in December?"]


def test_answers_for_images_attach_the_images():
    images = [MLLMImage(url="https://example.gov/page-1.png")]
    prompt = MLLMSummarizationTemplate.generate_answers(QUESTIONS, images)
    assert isinstance(prompt, list)
    assert prompt[1:] == images
    assert QUESTIONS[0] in prompt[0]
    assert "MLLMImage" not in prompt[0]


def test_answers_for_text_stay_a_text_prompt():
    prompt = MLLMSummarizationTemplate.generate_answers(QUESTIONS, "A summary.")
    assert isinstance(prompt, str)
    assert "A summary." in prompt
