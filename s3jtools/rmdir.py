"""
Remove empty buckets or folders, with confirmation for recursive removal.
"""

import argparse
from dataclasses import dataclass
from datetime import datetime
import sys
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

from .access import create_s3_client
from .config import ConfigError, read_config
from .display import format_bucket, format_target
from .paths import parse_directory_target


class RemovalError(Exception):
    """
    Raised when a bucket or folder cannot be removed safely.
    """


@dataclass(frozen=True)
class ObjectInfo:
    """
    Metadata used to preview and recheck an object before deletion.
    """

    size: int
    etag: str
    modified: datetime


def _ensure_unversioned(client: Any, bucket: str) -> None:
    """
    Refuse versioned, suspended, or unrecognised bucket versioning states.
    """

    status = client.get_bucket_versioning(Bucket=bucket).get("Status")
    if status is not None:
        quoted_bucket = repr(bucket)
        bucket_label = (
            quoted_bucket[0] + format_bucket(quoted_bucket[1:-1], sys.stderr)
            + quoted_bucket[-1]
        )
        raise RemovalError(
            f"Cannot remove from bucket {bucket_label}: versioning status is {status!r}"
        )


def _list_objects(
    client: Any, bucket: str, prefix: str, *, limit: int | None = None
) -> dict[str, ObjectInfo]:
    """
    List a prefix, optionally stopping after a bounded number of objects.
    """

    result: dict[str, ObjectInfo] = {}
    token: str | None = None
    seen_tokens: set[str] = set()
    while True:
        request: dict[str, Any] = {
            "Bucket": bucket,
            "Prefix": prefix,
            "MaxKeys": min(limit, 1000) if limit is not None else 1000,
        }
        if token is not None:
            request["ContinuationToken"] = token
        response = client.list_objects_v2(**request)
        truncated = response.get("IsTruncated")
        objects = response.get("Contents", [])
        if not isinstance(truncated, bool) or not isinstance(objects, list):
            raise RemovalError("The S3 endpoint returned an invalid object listing")
        for item in objects:
            if not isinstance(item, dict):
                raise RemovalError("The S3 endpoint returned invalid object metadata")
            key = item.get("Key")
            size = item.get("Size")
            etag = item.get("ETag")
            modified = item.get("LastModified")
            if (
                not isinstance(key, str)
                or not key.startswith(prefix)
                or key in result
                or not isinstance(size, int)
                or isinstance(size, bool)
                or size < 0
                or not isinstance(etag, str)
                or not etag
                or not isinstance(modified, datetime)
            ):
                raise RemovalError("The S3 endpoint returned invalid object metadata")
            result[key] = ObjectInfo(size, etag, modified)
            if limit is not None and len(result) >= limit:
                return result
        if not truncated:
            return result
        token = response.get("NextContinuationToken")
        if not isinstance(token, str) or not token or token in seen_tokens:
            raise RemovalError("The S3 endpoint returned an invalid continuation token")
        seen_tokens.add(token)


def _is_folder(prefix: str, objects: dict[str, ObjectInfo]) -> bool:
    """
    Identify a nonempty prefix or a zero-byte trailing-slash folder marker.
    """

    return any(key != prefix for key in objects) or (
        prefix in objects and objects[prefix].size == 0
    )


def _check_object(client: Any, bucket: str, key: str, expected: ObjectInfo) -> None:
    """
    Recheck object metadata immediately before deleting it.
    """

    current = client.head_object(Bucket=bucket, Key=key)
    modified = current.get("LastModified")
    expected_modified = expected.modified
    if isinstance(modified, datetime) and modified.microsecond == 0:
        expected_modified = expected_modified.replace(microsecond=0)
    if (
        current.get("ContentLength") != expected.size
        or current.get("ETag") != expected.etag
        or not isinstance(modified, datetime)
        or modified != expected_modified
    ):
        raise RemovalError(f"Object changed since the preview: {key!r}")


def _confirm() -> bool:
    """
    Require an affirmative response before forced deletion.
    """

    try:
        answer = input("Permanently delete these contents? [y/N] ")
    except EOFError:
        return False
    return answer.strip().lower() in {"y", "yes"}


def _remove_empty(client: Any, bucket: str, prefix: str, target: str) -> None:
    """
    Delete an empty bucket or a zero-byte empty-folder marker.
    """

    objects = _list_objects(client, bucket, prefix, limit=2 if prefix else 1)
    if prefix:
        if not _is_folder(prefix, objects):
            raise RemovalError(f"Not an existing folder: {target}")
        if len(objects) != 1 or prefix not in objects:
            raise RemovalError(f"Folder is not empty: {target}")
    elif objects:
        raise RemovalError(f"Bucket is not empty: {target}")

    _ensure_unversioned(client, bucket)
    if objects != _list_objects(client, bucket, prefix, limit=2 if prefix else 1):
        raise RemovalError("Contents changed during the empty check; nothing deleted")
    if prefix:
        _check_object(client, bucket, prefix, objects[prefix])
        response = client.delete_object(Bucket=bucket, Key=prefix)
        if response.get("DeleteMarker"):
            raise RemovalError(
                "The folder marker was hidden by a versioned delete; "
                "its removal could not be completed"
            )
        try:
            if _list_objects(client, bucket, prefix, limit=1):
                raise RemovalError("Folder contents remain")
        except (RemovalError, ClientError, BotoCoreError, OSError) as error:
            raise RemovalError(
                f"Folder marker was deleted but removal could not be verified: {error}"
            ) from error
    else:
        client.delete_bucket(Bucket=bucket)
    print(f"Removed: {format_target(target, sys.stdout)}")


def _remove_forced(client: Any, bucket: str, prefix: str, target: str) -> None:
    """
    Preview, confirm, recheck, and delete exactly the listed objects.
    """

    objects = _list_objects(client, bucket, prefix)
    if prefix and not _is_folder(prefix, objects):
        raise RemovalError(f"Not an existing folder: {target}")
    count = len(objects)
    total = sum(item.size for item in objects.values())
    print(
        f"Would delete {count} objects ({total} bytes) from "
        f"{format_target(target, sys.stdout)}."
    )
    if not _confirm():
        print("No changes applied.")
        return

    _ensure_unversioned(client, bucket)
    if objects != _list_objects(client, bucket, prefix):
        raise RemovalError("Contents changed since the preview; nothing deleted")

    deleted = 0
    try:
        for key, expected in objects.items():
            _check_object(client, bucket, key, expected)
            response = client.delete_object(Bucket=bucket, Key=key)
            deleted += 1
            if response.get("DeleteMarker"):
                raise RemovalError("A versioned delete marker was created")
        if _list_objects(client, bucket, prefix, limit=1):
            raise RemovalError("New or undeleted objects remain")
        if not prefix:
            _ensure_unversioned(client, bucket)
            client.delete_bucket(Bucket=bucket)
    except (RemovalError, ClientError, BotoCoreError, OSError) as error:
        raise RemovalError(
            f"Stopped after deleting {deleted} objects (confirmed); "
            f"a failed request may have completed: {error}"
        ) from error
    except KeyboardInterrupt as error:
        raise RemovalError(
            f"Interrupted after deleting {deleted} objects (confirmed); "
            "an interrupted request may have completed"
        ) from error
    print(f"Removed: {format_target(target, sys.stdout)}")


def run_rmdir_command(arguments: list[str], config_file: str | None) -> int:
    """
    Parse and run an rmdir operation using the selected endpoint alias.
    """

    parser = argparse.ArgumentParser(
        prog="s3j rmdir",
        description="Remove an empty bucket or folder, or confirm recursive removal.",
    )
    parser.add_argument("--force", action="store_true", help="Preview and confirm deletion")
    parser.add_argument("target", metavar="ENDPOINT/BUCKET[/FOLDER]")
    parsed = parser.parse_args(arguments)

    try:
        endpoint, bucket, prefix = parse_directory_target(
            parsed.target, read_config(config_file)
        )
        client = create_s3_client(endpoint)
        _ensure_unversioned(client, bucket)
        if parsed.force:
            _remove_forced(client, bucket, prefix, parsed.target)
        else:
            _remove_empty(client, bucket, prefix, parsed.target)
    except (ConfigError, RemovalError, ClientError, BotoCoreError, OSError) as error:
        message = str(error)
        if parsed.target and message.endswith(f": {parsed.target}"):
            message = (
                message[:-len(parsed.target)] + format_target(parsed.target, sys.stderr)
            )
        print(f"s3j: error: {message}", file=sys.stderr)
        return 2
    return 0
