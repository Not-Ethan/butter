import boto3
import pytest
from moto import mock_aws

from butter.storage import StorageClient


@pytest.fixture
def s3_bucket():
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket="butter-test")
        yield "butter-test"


def test_put_and_get(s3_bucket):
    storage = StorageClient(
        bucket=s3_bucket,
        endpoint_url=None,
        access_key_id="x",
        secret_access_key="y",
    )
    storage.put("docs/abc.txt", b"hello", content_type="text/plain")
    body = storage.get("docs/abc.txt")
    assert body == b"hello"


def test_presigned_url_returned(s3_bucket):
    storage = StorageClient(
        bucket=s3_bucket,
        endpoint_url=None,
        access_key_id="x",
        secret_access_key="y",
    )
    url = storage.signed_url("docs/abc.txt", expires_in=60)
    assert "docs/abc.txt" in url
    assert "Signature" in url or "X-Amz-Signature" in url
