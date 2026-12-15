from evaluation.utility import document as document_utility
from evaluation.utility.schema import Document

"""
Tests to assert that evaluation documents are read from S3 when pinned there, and from their URL otherwise.
"""

URL = "https://example.gov/files/MINUTES%20December%202024.pdf"


class FakeS3Client:
    def __init__(self):
        self.calls = []

    def download_file(self, bucket, key, local_path):
        self.calls.append((bucket, key, local_path))


def _patch(monkeypatch):
    client = FakeS3Client()
    url_downloads = []
    monkeypatch.setattr(document_utility.boto3, "client", lambda service: client)
    monkeypatch.setattr(
        document_utility,
        "get_file",
        lambda url, output_path: url_downloads.append((url, output_path)),
    )
    monkeypatch.setattr(
        document_utility, "pdf_to_attachments", lambda *args, **kwargs: []
    )
    return client, url_downloads


def test_downloads_pinned_copy_from_s3(monkeypatch, tmp_path):
    client, url_downloads = _patch(monkeypatch)
    doc = Document(
        file_name="MINUTES%20December%202024.pdf",
        url=URL,
        s3_key="/truthset/minutes.pdf",
        category="Agenda",
    )
    document_utility.add_images_to_document(
        doc, str(tmp_path), 7, s3_bucket="asap-pdf-staging-documents"
    )
    assert client.calls == [
        (
            "asap-pdf-staging-documents",
            "/truthset/minutes.pdf",
            f"{tmp_path}/MINUTES%20December%202024/MINUTES%20December%202024.pdf",
        )
    ]
    assert url_downloads == []


def test_downloads_from_url_without_bucket(monkeypatch, tmp_path):
    client, url_downloads = _patch(monkeypatch)
    doc = Document(
        file_name="MINUTES%20December%202024.pdf",
        url=URL,
        s3_key="/truthset/minutes.pdf",
        category="Agenda",
    )
    document_utility.add_images_to_document(doc, str(tmp_path), 7)
    assert client.calls == []
    assert url_downloads == [(URL, f"{tmp_path}/MINUTES%20December%202024")]
