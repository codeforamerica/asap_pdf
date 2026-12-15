from document_inference import helpers

"""
Tests to assert that documents pinned in S3 are downloaded under their public URL's file name.
"""


class FakeS3Client:
    def __init__(self):
        self.calls = []

    def download_file(self, bucket, key, local_path):
        self.calls.append((bucket, key, local_path))
        with open(local_path, "w") as f:
            f.write("Pinned pdf content!")


def test_get_s3_file(monkeypatch, tmp_path):
    client = FakeS3Client()
    monkeypatch.setattr(helpers.boto3, "client", lambda service: client)
    local_path = helpers.get_s3_file(
        "asap-pdf-staging-documents",
        "/truthset/minutes.pdf",
        "https://example.gov/files/MINUTES%20December%202024.pdf",
        str(tmp_path),
    )
    assert local_path == f"{tmp_path}/MINUTES%20December%202024.pdf"
    assert client.calls == [
        ("asap-pdf-staging-documents", "/truthset/minutes.pdf", local_path)
    ]
    with open(local_path) as f:
        assert f.read() == "Pinned pdf content!"
