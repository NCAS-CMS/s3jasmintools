"""
Tests for safe bucket and folder removal.
"""

from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

from botocore.stub import Stubber
from botocore.exceptions import ClientError
import pytest

from s3jasmintools import cli
from s3jasmintools.access import create_s3_client
from s3jasmintools.config import Endpoint


class FakeStore:
    """
    Represent a small unversioned S3 bucket without making network requests.
    """

    def __init__(self, objects=None, status=None):
        """
        Initialise object metadata and operation tracking.
        """

        self.objects = dict(objects or {})
        self.status = status
        self.deleted = []
        self.bucket_deleted = False

    def get_bucket_versioning(self, **kwargs):
        """
        Return the configured versioning state.
        """

        return {"Status": self.status} if self.status else {}

    def list_objects_v2(self, **kwargs):
        """
        Return a page of objects matching the requested literal prefix.
        """

        prefix = kwargs.get("Prefix", "")
        keys = sorted(key for key in self.objects if key.startswith(prefix))
        start = int(kwargs.get("ContinuationToken", "0"))
        end = start + kwargs.get("MaxKeys", 1000)
        page = keys[start:end]
        response = {
            "Contents": [
                {"Key": key, **self.objects[key]} for key in page
            ],
            "IsTruncated": end < len(keys),
        }
        if response["IsTruncated"]:
            response["NextContinuationToken"] = str(end)
        return response

    def head_object(self, **kwargs):
        """
        Return the current metadata for a single object.
        """

        item = self.objects[kwargs["Key"]]
        return {
            "ETag": item["ETag"],
            "ContentLength": item["Size"],
            "LastModified": item["LastModified"],
        }

    def delete_object(self, **kwargs):
        """
        Delete one object and record the operation.
        """

        key = kwargs["Key"]
        self.deleted.append(key)
        del self.objects[key]
        return {}

    def delete_bucket(self, **kwargs):
        """
        Reject deletion if the bucket still has objects.
        """

        if self.objects:
            raise ClientError(
                {"Error": {"Code": "BucketNotEmpty", "Message": "not empty"}},
                "DeleteBucket",
            )
        self.bucket_deleted = True
        return {}


def object_info(size, tag="etag"):
    """
    Construct realistic metadata for one object.
    """

    return {
        "Size": size,
        "ETag": f'"{tag}"',
        "LastModified": datetime(2026, 12, 23, tzinfo=timezone.utc),
    }


@pytest.fixture
def setup_store(monkeypatch):
    """
    Configure the CLI with a fake endpoint and a caller-selected store.
    """

    endpoint = Endpoint("jasmin", "https://objects", "access", "secret")

    def configure(store):
        """
        Use the specified fake store for all rmdir requests.
        """

        monkeypatch.setattr(
            "s3jasmintools.rmdir.read_config",
            Mock(return_value={"jasmin": endpoint}),
        )
        monkeypatch.setattr(
            "s3jasmintools.rmdir.create_s3_client", Mock(return_value=store)
        )

    return configure


def test_empty_bucket_is_deleted_without_prompt(setup_store, monkeypatch):
    """
    A genuinely empty bucket can be deleted without force.
    """

    store = FakeStore()
    setup_store(store)
    monkeypatch.setattr("builtins.input", Mock(side_effect=AssertionError("prompt")))
    assert cli.main(["rmdir", "jasmin/bucket"]) == 0
    assert store.bucket_deleted


def test_forced_empty_bucket_still_requires_confirmation(
    setup_store, monkeypatch, capsys
):
    """
    Force previews and confirms bucket deletion even when no objects exist.
    """

    store = FakeStore()
    setup_store(store)
    monkeypatch.setattr("builtins.input", Mock(return_value="y"))
    assert cli.main(["--force", "rmdir", "jasmin/bucket"]) == 0
    assert "0 objects (0 bytes)" in capsys.readouterr().out
    assert store.bucket_deleted


def test_nonempty_bucket_is_not_deleted(setup_store, capsys):
    """
    Non-forced removal must not remove any contents of a nonempty bucket.
    """

    store = FakeStore({"file": object_info(5)})
    setup_store(store)
    assert cli.main(["rmdir", "jasmin/bucket"]) == 2
    assert "not empty" in capsys.readouterr().err.lower()
    assert store.objects and not store.bucket_deleted


def test_rmdir_colours_preview_and_success(setup_store, monkeypatch, capsys):
    """
    Highlight the alias and bucket in deletion previews and confirmations.
    """

    store = FakeStore()
    setup_store(store)
    monkeypatch.setattr("builtins.input", Mock(return_value="y"))
    monkeypatch.setattr("sys.stdout.isatty", Mock(return_value=True))
    monkeypatch.delenv("NO_COLOR", raising=False)
    assert cli.main(["--force", "rmdir", "jasmin/bucket"]) == 0
    target = "\x1b[36mjasmin\x1b[0m/\x1b[35mbucket\x1b[0m"
    assert capsys.readouterr().out == (
        f"Would delete 0 objects (0 bytes) from {target}.\nRemoved: {target}\n"
    )


def test_rmdir_error_uses_stderr_terminal_state(setup_store, monkeypatch, capsys):
    """
    Target names in errors use stderr's terminal state rather than stdout's.
    """

    store = FakeStore({"file": object_info(5)})
    setup_store(store)
    monkeypatch.setattr("sys.stdout.isatty", Mock(return_value=False))
    monkeypatch.setattr("sys.stderr.isatty", Mock(return_value=True))
    monkeypatch.delenv("NO_COLOR", raising=False)
    assert cli.main(["rmdir", "jasmin/bucket"]) == 2
    assert capsys.readouterr().err == (
        "s3j: error: Bucket is not empty: "
        "\x1b[36mjasmin\x1b[0m/\x1b[35mbucket\x1b[0m\n"
    )


def test_versioning_error_colours_the_displayed_bucket(setup_store, monkeypatch, capsys):
    """
    A bucket shown without an alias is still highlighted in terminal errors.
    """

    setup_store(FakeStore(status="Enabled"))
    monkeypatch.setattr("sys.stderr.isatty", Mock(return_value=True))
    monkeypatch.delenv("NO_COLOR", raising=False)
    assert cli.main(["rmdir", "jasmin/bucket"]) == 2
    assert capsys.readouterr().err == (
        "s3j: error: Cannot remove from bucket "
        "'\x1b[35mbucket\x1b[0m': versioning status is 'Enabled'\n"
    )


def test_empty_folder_marker_is_removed_but_neighbours_are_preserved(setup_store):
    """
    Only the zero-byte slash marker identifies and removes an empty folder.
    """

    store = FakeStore({
        "folder/": object_info(0), "folder": object_info(7),
        "folder-other/file": object_info(4),
    })
    setup_store(store)
    assert cli.main(["rmdir", "jasmin/bucket/folder"]) == 0
    assert store.deleted == ["folder/"]
    assert set(store.objects) == {"folder", "folder-other/file"}
    assert not store.bucket_deleted


@pytest.mark.parametrize("force", [False, True])
@pytest.mark.parametrize("whole_second", [False, True])
def test_head_timestamp_matches_listing(
    setup_store, monkeypatch, force, whole_second
):
    """
    Matching fractional and whole-second HEAD timestamps permit removal.
    """

    marker = object_info(0)
    marker["LastModified"] = marker["LastModified"].replace(microsecond=702000)
    store = FakeStore({"folder/": marker})
    original_head = store.head_object

    def whole_second_head(**kwargs):
        """
        Model the HTTP Last-Modified header's second precision.
        """

        result = original_head(**kwargs)
        if whole_second:
            result["LastModified"] = result["LastModified"].replace(microsecond=0)
        return result

    store.head_object = whole_second_head
    setup_store(store)
    if force:
        monkeypatch.setattr("builtins.input", Mock(return_value="y"))
    arguments = ["--force", "rmdir"] if force else ["rmdir"]
    assert cli.main([*arguments, "jasmin/bucket/folder"]) == 0
    assert store.deleted == ["folder/"]


@pytest.mark.parametrize(
    "change", ["size", "etag", "second", "fraction", "missing", "invalid"]
)
def test_head_metadata_changes_are_still_rejected(
    setup_store, monkeypatch, capsys, change
):
    """
    Real metadata changes and missing timestamps remain deletion errors.
    """

    marker = object_info(0)
    marker["LastModified"] = marker["LastModified"].replace(microsecond=702000)
    store = FakeStore({"folder/": marker})
    original_head = store.head_object

    def changed_head(**kwargs):
        """
        Change one metadata field in the final HEAD response.
        """

        result = original_head(**kwargs)
        if change == "size":
            result["ContentLength"] = 1
            result["LastModified"] = result["LastModified"].replace(microsecond=0)
        elif change == "etag":
            result["ETag"] = '"different"'
            result["LastModified"] = result["LastModified"].replace(microsecond=0)
        elif change == "second":
            result["LastModified"] = (
                result["LastModified"].replace(microsecond=0) + timedelta(seconds=1)
            )
        elif change == "fraction":
            result["LastModified"] = result["LastModified"].replace(microsecond=703000)
        elif change == "missing":
            result.pop("LastModified")
        else:
            result["LastModified"] = "invalid"
        return result

    store.head_object = changed_head
    setup_store(store)
    assert cli.main(["rmdir", "jasmin/bucket/folder"]) == 2
    assert "changed" in capsys.readouterr().err.lower()
    assert not store.deleted


def test_snapshot_recheck_preserves_fractional_precision(
    setup_store, monkeypatch, capsys
):
    """
    A subsecond change between complete listings still prevents forced deletion.
    """

    item = object_info(1)
    item["LastModified"] = item["LastModified"].replace(microsecond=702000)
    store = FakeStore({"file": item})
    setup_store(store)

    def confirm(prompt):
        """
        Change only the fractional timestamp after the preview.
        """

        store.objects["file"]["LastModified"] = (
            store.objects["file"]["LastModified"].replace(microsecond=703000)
        )
        return "y"

    monkeypatch.setattr("builtins.input", confirm)
    assert cli.main(["--force", "rmdir", "jasmin/bucket"]) == 2
    assert "changed" in capsys.readouterr().err.lower()
    assert not store.deleted


def test_new_child_after_empty_marker_deletion_is_reported(setup_store, capsys):
    """
    A new child must not be hidden by a successful folder-removal message.
    """

    store = FakeStore({"folder/": object_info(0)})
    original_delete = store.delete_object

    def add_child(**kwargs):
        """
        Add a child as the empty folder marker is removed.
        """

        result = original_delete(**kwargs)
        store.objects["folder/new"] = object_info(1)
        return result

    store.delete_object = add_child
    setup_store(store)
    assert cli.main(["rmdir", "jasmin/bucket/folder"]) == 2
    assert "marker was deleted" in capsys.readouterr().err
    assert set(store.objects) == {"folder/new"}


@pytest.mark.parametrize(
    "objects",
    [
        {"folder/file": object_info(1)},
        {"folder/": object_info(0), "folder/file": object_info(1)},
    ],
)
def test_nonempty_folder_is_not_deleted(setup_store, capsys, objects):
    """
    A folder containing objects requires force even when it has a marker.
    """

    store = FakeStore(objects)
    setup_store(store)
    assert cli.main(["rmdir", "jasmin/bucket/folder/"]) == 2
    assert "not empty" in capsys.readouterr().err.lower()
    assert store.objects == objects


@pytest.mark.parametrize("objects", [{}, {"folder": object_info(0)}, {"folder/": object_info(1)}])
def test_missing_or_nonfolder_target_is_rejected(setup_store, objects, capsys):
    """
    An absent prefix or nonempty slash object alone is not an empty folder.
    """

    store = FakeStore(objects)
    setup_store(store)
    assert cli.main(["rmdir", "jasmin/bucket/folder"]) == 2
    assert "folder" in capsys.readouterr().err.lower()
    assert store.deleted == []


def test_forced_folder_previews_confirms_and_deletes_only_prefix(
    setup_store, monkeypatch, capsys
):
    """
    Force reports the complete size and count before deleting the chosen prefix.
    """

    store = FakeStore({
        "folder/": object_info(0),
        "folder/a": object_info(3),
        "folder/sub/b": object_info(7),
        "folderish/x": object_info(11),
    })
    setup_store(store)

    def confirm(prompt):
        """
        Check that the summary appears before the confirmation prompt.
        """

        output = capsys.readouterr().out
        assert "3 objects" in output and "10 bytes" in output
        assert not store.deleted
        assert "[y/N]" in prompt
        return "y"

    monkeypatch.setattr("builtins.input", confirm)
    assert cli.main(["--force", "rmdir", "jasmin/bucket/folder"]) == 0
    assert set(store.deleted) == {"folder/", "folder/a", "folder/sub/b"}
    assert set(store.objects) == {"folderish/x"}
    assert not store.bucket_deleted


def test_forced_bucket_pages_and_deletes_all_previewed_objects(
    setup_store, monkeypatch, capsys
):
    """
    Large buckets are completely counted and removed across listing pages.
    """

    store = FakeStore({f"file{i:04}": object_info(2) for i in range(1001)})
    setup_store(store)
    monkeypatch.setattr("builtins.input", Mock(return_value="yes"))
    assert cli.main(["rmdir", "--force", "jasmin/bucket"]) == 0
    output = capsys.readouterr().out
    assert "1001 objects" in output and "2002 bytes" in output
    assert len(store.deleted) == 1001 and store.bucket_deleted


@pytest.mark.parametrize("answer", ["n", "", "no"])
def test_declined_forced_deletion_never_mutates(setup_store, monkeypatch, answer):
    """
    A negative or empty answer leaves all objects and the bucket intact.
    """

    store = FakeStore({"file": object_info(3)})
    setup_store(store)
    monkeypatch.setattr("builtins.input", Mock(return_value=answer))
    assert cli.main(["--force", "rmdir", "jasmin/bucket"]) == 0
    assert store.objects and not store.deleted and not store.bucket_deleted


def test_eof_during_confirmation_never_mutates(setup_store, monkeypatch):
    """
    An unavailable confirmation is treated as a refusal.
    """

    store = FakeStore({"file": object_info(3)})
    setup_store(store)
    monkeypatch.setattr("builtins.input", Mock(side_effect=EOFError))
    assert cli.main(["--force", "rmdir", "jasmin/bucket"]) == 0
    assert store.objects and not store.deleted and not store.bucket_deleted


@pytest.mark.parametrize("status", ["Enabled", "Suspended"])
@pytest.mark.parametrize("force", [False, True])
def test_versioned_bucket_is_refused(setup_store, status, force, capsys):
    """
    Enabled and suspended versioning are rejected without deleting anything.
    """

    store = FakeStore({"file": object_info(1)}, status=status)
    setup_store(store)
    args = ["--force", "rmdir"] if force else ["rmdir"]
    assert cli.main([*args, "jasmin/bucket"]) == 2
    assert "version" in capsys.readouterr().err.lower()
    assert store.objects and not store.deleted


@pytest.mark.parametrize("change", ["add", "modify"])
def test_changed_snapshot_is_rejected_before_deletion(
    setup_store, monkeypatch, capsys, change
):
    """
    Changed contents between preview and confirmation abort the operation.
    """

    store = FakeStore({"file": object_info(3)})
    setup_store(store)

    def confirm(prompt):
        """
        Simulate another writer while the confirmation is pending.
        """

        if change == "add":
            store.objects["new"] = object_info(4)
        else:
            store.objects["file"] = object_info(9, "updated")
        return "y"

    monkeypatch.setattr("builtins.input", confirm)
    assert cli.main(["--force", "rmdir", "jasmin/bucket"]) == 2
    assert "changed" in capsys.readouterr().err.lower()
    assert not store.deleted and not store.bucket_deleted


def test_per_object_recheck_stops_changed_object(setup_store, monkeypatch, capsys):
    """
    Object changes after the full snapshot recheck stop that object's deletion.
    """

    store = FakeStore({"file": object_info(3)})
    original_head = store.head_object

    def changed_head(**kwargs):
        """
        Simulate an update immediately before the individual object check.
        """

        store.objects["file"] = object_info(9, "updated")
        return original_head(**kwargs)

    store.head_object = changed_head
    setup_store(store)
    monkeypatch.setattr("builtins.input", Mock(return_value="y"))
    assert cli.main(["--force", "rmdir", "jasmin/bucket"]) == 2
    assert "changed" in capsys.readouterr().err.lower()
    assert not store.deleted and not store.bucket_deleted


def test_new_object_during_deletion_is_not_removed(setup_store, monkeypatch, capsys):
    """
    Objects added after confirmation are not deleted or hidden by bucket removal.
    """

    store = FakeStore({"file": object_info(3)})
    original_delete = store.delete_object

    def add_new(**kwargs):
        """
        Add a different object as the previewed object is removed.
        """

        result = original_delete(**kwargs)
        store.objects["new"] = object_info(4)
        return result

    store.delete_object = add_new
    setup_store(store)
    monkeypatch.setattr("builtins.input", Mock(return_value="y"))
    assert cli.main(["--force", "rmdir", "jasmin/bucket"]) == 2
    assert "remain" in capsys.readouterr().err.lower()
    assert set(store.objects) == {"new"} and not store.bucket_deleted


def test_versioning_enabled_during_confirmation_aborts(setup_store, monkeypatch, capsys):
    """
    A bucket becoming versioned after the preview is not emptied.
    """

    store = FakeStore({"file": object_info(3)})
    setup_store(store)

    def confirm(prompt):
        """
        Enable versioning while the confirmation is pending.
        """

        store.status = "Enabled"
        return "y"

    monkeypatch.setattr("builtins.input", confirm)
    assert cli.main(["--force", "rmdir", "jasmin/bucket"]) == 2
    assert "version" in capsys.readouterr().err.lower()
    assert not store.deleted


def test_versioned_delete_response_stops_immediately(setup_store, monkeypatch, capsys):
    """
    A service reporting a newly created delete marker stops further deletion.
    """

    store = FakeStore({"a": object_info(1), "b": object_info(2)})
    original_delete = store.delete_object

    def versioned_delete(**kwargs):
        """
        Simulate versioning becoming enabled after the final state check.
        """

        original_delete(**kwargs)
        return {"DeleteMarker": True}

    store.delete_object = versioned_delete
    setup_store(store)
    monkeypatch.setattr("builtins.input", Mock(return_value="y"))
    assert cli.main(["--force", "rmdir", "jasmin/bucket"]) == 2
    assert "delete marker" in capsys.readouterr().err.lower()
    assert store.deleted == ["a"] and not store.bucket_deleted


def test_version_check_failure_is_not_treated_as_unversioned(setup_store, capsys):
    """
    Permission errors checking versioning must prevent deletion.
    """

    store = FakeStore()
    store.get_bucket_versioning = Mock(side_effect=ClientError(
        {"Error": {"Code": "AccessDenied", "Message": "denied"}},
        "GetBucketVersioning",
    ))
    setup_store(store)
    assert cli.main(["rmdir", "jasmin/bucket"]) == 2
    assert "AccessDenied" in capsys.readouterr().err
    assert not store.bucket_deleted


def test_forced_removal_uses_s3_operations_and_literal_prefix(monkeypatch, capsys):
    """
    Verify actual boto3 request shapes without contacting a remote service.
    """

    endpoint = Endpoint("jasmin", "https://objects.example", "access", "secret")
    client = create_s3_client(endpoint)
    item = {"Key": "folder/file", **object_info(4)}
    listing = {"Contents": [item], "IsTruncated": False}
    request = {"Bucket": "bucket", "Prefix": "folder/", "MaxKeys": 1000}
    monkeypatch.setattr(
        "s3jasmintools.rmdir.read_config", Mock(return_value={"jasmin": endpoint})
    )
    monkeypatch.setattr("s3jasmintools.rmdir.create_s3_client", Mock(return_value=client))
    monkeypatch.setattr("builtins.input", Mock(return_value="y"))
    with Stubber(client) as stub:
        stub.add_response("get_bucket_versioning", {}, {"Bucket": "bucket"})
        stub.add_response("list_objects_v2", listing, request)
        stub.add_response("get_bucket_versioning", {}, {"Bucket": "bucket"})
        stub.add_response("list_objects_v2", listing, request)
        stub.add_response(
            "head_object",
            {
                "ContentLength": 4,
                "ETag": item["ETag"],
                "LastModified": item["LastModified"],
            },
            {"Bucket": "bucket", "Key": "folder/file"},
        )
        stub.add_response(
            "delete_object", {}, {"Bucket": "bucket", "Key": "folder/file"}
        )
        stub.add_response(
            "list_objects_v2",
            {"IsTruncated": False},
            {"Bucket": "bucket", "Prefix": "folder/", "MaxKeys": 1},
        )
        assert cli.main(["--force", "rmdir", "jasmin/bucket/folder"]) == 0
        stub.assert_no_pending_responses()
    assert "1 objects (4 bytes)" in capsys.readouterr().out


def test_deletion_error_reports_partial_progress(setup_store, monkeypatch, capsys):
    """
    A later S3 failure reports that some objects were already deleted.
    """

    store = FakeStore({"a": object_info(1), "b": object_info(2)})
    original_delete = store.delete_object

    def fail_second(**kwargs):
        """
        Fail the second deletion to model a permissions or network failure.
        """

        if kwargs["Key"] == "b":
            raise ClientError(
                {"Error": {"Code": "AccessDenied", "Message": "denied"}},
                "DeleteObject",
            )
        return original_delete(**kwargs)

    store.delete_object = fail_second
    setup_store(store)
    monkeypatch.setattr("builtins.input", Mock(return_value="y"))
    assert cli.main(["--force", "rmdir", "jasmin/bucket"]) == 2
    assert "1 object" in capsys.readouterr().err
    assert store.deleted == ["a"] and not store.bucket_deleted


def test_interrupted_deletion_reports_partial_progress(setup_store, monkeypatch, capsys):
    """
    Interrupting recursive deletion reports its non-transactional state.
    """

    store = FakeStore({"a": object_info(1), "b": object_info(2)})
    original_delete = store.delete_object

    def interrupt_second(**kwargs):
        """
        Interrupt the second deletion after the first has completed.
        """

        if kwargs["Key"] == "b":
            raise KeyboardInterrupt
        return original_delete(**kwargs)

    store.delete_object = interrupt_second
    setup_store(store)
    monkeypatch.setattr("builtins.input", Mock(return_value="y"))
    assert cli.main(["--force", "rmdir", "jasmin/bucket"]) == 2
    output = capsys.readouterr().err
    assert "Interrupted" in output and "1 object" in output
    assert store.deleted == ["a"] and not store.bucket_deleted
