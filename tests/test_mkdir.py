"""
Tests for creating empty S3 folder markers.
"""

from unittest.mock import Mock

from botocore.exceptions import ClientError
from botocore.stub import Stubber
import pytest

from s3jasmintools import cli
from s3jasmintools.access import create_s3_client
from s3jasmintools.config import Endpoint


def missing_key(code="404"):
    """
    Return an S3 missing-object error.
    """

    return ClientError({"Error": {"Code": code, "Message": "not found"}}, "HeadObject")


@pytest.fixture
def setup_client(monkeypatch):
    """
    Configure a mocked endpoint and return its S3 client.
    """

    endpoint = Endpoint("jasmin", "https://objects.example", "access", "secret")
    client = Mock()

    def object_not_found(**kwargs):
        """
        Report that an exact object does not exist.
        """

        raise missing_key()

    client.head_object.side_effect = object_not_found
    client.list_objects_v2.return_value = {"IsTruncated": False}
    monkeypatch.setattr(
        "s3jasmintools.mkdir.read_config", Mock(return_value={"jasmin": endpoint})
    )
    monkeypatch.setattr("s3jasmintools.mkdir.create_s3_client", Mock(return_value=client))
    return client


@pytest.mark.parametrize("target", ["jasmin/bucket/a/b", "jasmin/bucket/a/b/"])
def test_create_empty_folder_marker(setup_client, target, capsys):
    """
    Both path forms create one zero-byte slash-terminated marker.
    """

    assert cli.main(["mkdir", target]) == 0
    setup_client.put_object.assert_called_once_with(
        Bucket="bucket", Key="a/b/", Body=b""
    )
    assert "created" in capsys.readouterr().out.lower()


def test_create_folder_colours_only_alias_and_bucket(setup_client, monkeypatch, capsys):
    """
    Interactive success messages distinguish the alias and bucket.
    """

    monkeypatch.setattr("sys.stdout.isatty", Mock(return_value=True))
    monkeypatch.delenv("NO_COLOR", raising=False)
    assert cli.main(["mkdir", "jasmin/bucket/a/b"]) == 0
    assert capsys.readouterr().out == (
        "Folder created: \x1b[36mjasmin\x1b[0m/\x1b[35mbucket\x1b[0m/a/b\n"
    )


@pytest.mark.parametrize("key", ["folder/", "folder/file"])
def test_existing_folder_is_rejected(setup_client, key, capsys):
    """
    Both explicit folder markers and implicit folder prefixes already exist.
    """

    setup_client.list_objects_v2.return_value = {
        "Contents": [{"Key": key}], "IsTruncated": False
    }
    assert cli.main(["mkdir", "jasmin/bucket/folder"]) == 2
    assert "already exists" in capsys.readouterr().err.lower()
    setup_client.put_object.assert_not_called()


def test_existing_object_at_folder_name_is_rejected(setup_client, capsys):
    """
    An ordinary object at the requested folder name is not overwritten.
    """

    setup_client.head_object.return_value = {"ContentLength": 0}
    setup_client.head_object.side_effect = None
    assert cli.main(["mkdir", "jasmin/bucket/folder"]) == 2
    assert "already exists" in capsys.readouterr().err.lower()
    setup_client.put_object.assert_not_called()


def test_marker_hidden_from_listing_is_not_overwritten(setup_client, capsys):
    """
    The exact marker is checked even when an eventually consistent listing is empty.
    """

    setup_client.head_object.side_effect = [missing_key(), {"ContentLength": 9}]
    assert cli.main(["mkdir", "jasmin/bucket/folder"]) == 2
    assert "already exists" in capsys.readouterr().err.lower()
    setup_client.put_object.assert_not_called()


@pytest.mark.parametrize("code", ["404", "NoSuchKey", "NotFound"])
def test_missing_object_codes_allow_creation(setup_client, code):
    """
    Recognised S3 missing-object responses permit marker creation.
    """

    setup_client.head_object.side_effect = [missing_key(code), missing_key(code)]
    assert cli.main(["mkdir", "jasmin/bucket/folder"]) == 0
    setup_client.put_object.assert_called_once()


@pytest.mark.parametrize(
    "response",
    [
        {},
        {"IsTruncated": True},
        {"IsTruncated": False, "Contents": [{"Key": "different/file"}]},
    ],
)
def test_invalid_listing_does_not_create_folder(setup_client, response, capsys):
    """
    An incomplete or inconsistent listing cannot establish that a folder is absent.
    """

    setup_client.list_objects_v2.return_value = response
    assert cli.main(["mkdir", "jasmin/bucket/folder"]) == 2
    assert "S3 endpoint returned" in capsys.readouterr().err
    setup_client.put_object.assert_not_called()


@pytest.mark.parametrize("target", ["jasmin", "jasmin/", "jasmin/bucket", "jasmin/bucket/"])
def test_target_must_be_a_folder(setup_client, target, capsys):
    """
    Bucket creation is deliberately left to the bucket command.
    """

    assert cli.main(["mkdir", target]) == 2
    assert "folder" in capsys.readouterr().err.lower()
    setup_client.put_object.assert_not_called()


@pytest.mark.parametrize("operation", ["head_object", "list_objects_v2", "put_object"])
def test_service_errors_are_reported_without_claiming_success(
    setup_client, operation, capsys
):
    """
    Authorization and service errors are not mistaken for an absent folder.
    """

    error = ClientError({"Error": {"Code": "AccessDenied", "Message": "denied"}}, operation)
    getattr(setup_client, operation).side_effect = error
    assert cli.main(["mkdir", "jasmin/bucket/folder"]) == 2
    captured = capsys.readouterr()
    assert "AccessDenied" in captured.err
    assert "created" not in captured.out.lower()


@pytest.mark.parametrize("operation", ["head_object", "list_objects_v2", "put_object"])
def test_missing_bucket_reports_that_mkdir_requires_an_existing_bucket(
    setup_client, operation, capsys
):
    """
    Explicit missing-bucket errors are explained at each S3 operation.
    """

    error = ClientError(
        {"Error": {"Code": "NoSuchBucket", "Message": "not found"}}, operation
    )
    getattr(setup_client, operation).side_effect = error
    assert cli.main(["mkdir", "jasmin/bucket/folder"]) == 2
    captured = capsys.readouterr()
    assert "mkdir only operates on pre-existing buckets" in captured.err
    assert "s3j bucket create" in captured.err
    assert "created" not in captured.out.lower()
    if operation != "put_object":
        setup_client.put_object.assert_not_called()


def test_mkdir_with_boto3_requests(monkeypatch, capsys):
    """
    Validate exact boto3 requests without accessing an object store.
    """

    endpoint = Endpoint("jasmin", "https://objects.example", "access", "secret")
    client = create_s3_client(endpoint)
    monkeypatch.setattr(
        "s3jasmintools.mkdir.read_config", Mock(return_value={"jasmin": endpoint})
    )
    monkeypatch.setattr("s3jasmintools.mkdir.create_s3_client", Mock(return_value=client))
    with Stubber(client) as stub:
        stub.add_client_error(
            "head_object", service_error_code="404", http_status_code=404,
            expected_params={"Bucket": "bucket", "Key": "a/b"},
        )
        stub.add_response(
            "list_objects_v2", {"IsTruncated": False},
            {"Bucket": "bucket", "Prefix": "a/b/", "MaxKeys": 1},
        )
        stub.add_client_error(
            "head_object", service_error_code="404", http_status_code=404,
            expected_params={"Bucket": "bucket", "Key": "a/b/"},
        )
        stub.add_response(
            "put_object", {}, {"Bucket": "bucket", "Key": "a/b/", "Body": b""}
        )
        assert cli.main(["mkdir", "jasmin/bucket/a/b"]) == 0
        stub.assert_no_pending_responses()
    assert "created" in capsys.readouterr().out.lower()
