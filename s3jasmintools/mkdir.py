"""
Create empty S3 folder markers without replacing existing paths.
"""

import argparse
import sys
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

from .access import create_s3_client
from .config import ConfigError, read_config
from .display import format_target
from .paths import parse_directory_target


class DirectoryError(Exception):
    """
    Raised when an empty folder cannot be created.
    """


def _ensure_object_missing(client: Any, bucket: str, key: str) -> None:
    """
    Refuse to replace an existing object or ignore an access error.
    """

    try:
        client.head_object(Bucket=bucket, Key=key)
    except ClientError as error:
        code = str(error.response.get("Error", {}).get("Code", ""))
        if code in {"404", "NoSuchKey", "NotFound"}:
            return
        raise
    raise DirectoryError(f"Object or folder already exists: {key}")


def _ensure_prefix_missing(client: Any, bucket: str, prefix: str) -> None:
    """
    Refuse to create a folder over an existing marker or populated prefix.
    """

    response = client.list_objects_v2(Bucket=bucket, Prefix=prefix, MaxKeys=1)
    objects = response.get("Contents", [])
    truncated = response.get("IsTruncated")
    if not isinstance(objects, list) or not isinstance(truncated, bool):
        raise DirectoryError("The S3 endpoint returned an invalid object listing")
    if objects:
        item = objects[0]
        if (
            not isinstance(item, dict)
            or not isinstance(item.get("Key"), str)
            or not item["Key"].startswith(prefix)
        ):
            raise DirectoryError("The S3 endpoint returned invalid object metadata")
        raise DirectoryError(f"Folder already exists: {prefix}")
    if truncated or response.get("CommonPrefixes") or response.get("KeyCount", 0):
        raise DirectoryError("The S3 endpoint returned an incomplete object listing")


def run_mkdir_command(arguments: list[str], config_file: str | None) -> int:
    """
    Create a single zero-byte folder marker using an endpoint alias.
    """

    parser = argparse.ArgumentParser(
        prog="s3j mkdir",
        description="Create an empty folder marker in an existing bucket.",
    )
    parser.add_argument("target", metavar="ENDPOINT/BUCKET/FOLDER")
    parsed = parser.parse_args(arguments)

    try:
        endpoint, bucket, prefix = parse_directory_target(
            parsed.target, read_config(config_file)
        )
        if not prefix:
            raise DirectoryError("Target must be a folder; use 's3j bucket create' for buckets")
        client = create_s3_client(endpoint)
        _ensure_object_missing(client, bucket, prefix[:-1])
        _ensure_prefix_missing(client, bucket, prefix)
        _ensure_object_missing(client, bucket, prefix)
        client.put_object(Bucket=bucket, Key=prefix, Body=b"")
    except ClientError as error:
        if error.response.get("Error", {}).get("Code") == "NoSuchBucket":
            print(
                "s3j: error: mkdir only operates on pre-existing buckets; "
                "use 's3j bucket create' to create a bucket",
                file=sys.stderr,
            )
        else:
            print(f"s3j: error: {error}", file=sys.stderr)
        return 2
    except (ConfigError, DirectoryError, BotoCoreError, OSError) as error:
        print(f"s3j: error: {error}", file=sys.stderr)
        return 2
    print(f"Folder created: {format_target(parsed.target, sys.stdout)}")
    return 0
