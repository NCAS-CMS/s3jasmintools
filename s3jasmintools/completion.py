"""
Alias and read-only S3 path completion.
"""

import argparse
from collections.abc import Iterable
import os

from .config import ConfigError, get_endpoint, read_config


def complete_aliases(aliases: Iterable[str], prefix: str) -> list[str]:
    """
    Return matching endpoint aliases with a trailing slash.
    """

    return [f"{name}/" for name in sorted(aliases) if name.startswith(prefix)]


def complete_remote(prefix: str, config_file: str | None = None) -> list[str]:
    """
    Complete an alias, bucket, or object prefix with at most one S3 request.
    """

    from argcomplete import warn

    try:
        aliases = read_config(config_file)
        if "/" not in prefix:
            return complete_aliases(aliases, prefix)

        alias, remainder = prefix.split("/", 1)
        if alias not in aliases:
            return []

        endpoint = get_endpoint(aliases, alias)
    except ConfigError:
        warn("s3j completion: unable to read or validate MinIO configuration")
        return []

    import boto3
    from botocore.config import Config
    from botocore.exceptions import BotoCoreError, ClientError

    try:
        client = boto3.client(
            "s3",
            endpoint_url=endpoint.url,
            aws_access_key_id=endpoint.access_key,
            aws_secret_access_key=endpoint.secret_key,
            config=Config(connect_timeout=1, read_timeout=2, retries={"total_max_attempts": 1}),
        )
        if "/" not in remainder:
            response = client.list_buckets()
            return [
                f"{alias}/{bucket['Name']}/"
                for bucket in response.get("Buckets", [])
                if bucket["Name"].startswith(remainder)
            ]

        bucket, key_prefix = remainder.split("/", 1)
        if not bucket:
            return []
        response = client.list_objects_v2(
            Bucket=bucket, Prefix=key_prefix, Delimiter="/", MaxKeys=1000
        )
        keys = [item["Key"] for item in response.get("Contents", [])]
        keys.extend(item["Prefix"] for item in response.get("CommonPrefixes", []))
        return [f"{alias}/{bucket}/{key}" for key in sorted(set(keys))]
    except (BotoCoreError, ClientError, OSError, ValueError):
        warn("s3j completion: unable to query the S3 endpoint")
        return []


def complete_paths(
    prefix: str, parsed_args: argparse.Namespace, **_kwargs: object
) -> list[str]:
    """
    Combine local file suggestions with alias and remote path suggestions.
    """

    from argcomplete.completers import FilesCompleter

    local_paths = list(FilesCompleter()(prefix=prefix))
    if parsed_args.config_pending:
        return local_paths
    return local_paths + complete_remote(prefix, parsed_args.config)


def start_completion() -> None:
    """
    Run argcomplete's protocol without changing normal s5cmd argument parsing.
    """

    import argcomplete
    from argcomplete.lexers import split_line

    from .cli import extract_config_argument

    words = split_line(os.environ["COMP_LINE"], int(os.environ["COMP_POINT"]))[3]
    try:
        _, config_file = extract_config_argument(words[1:])
        config_pending = False
    except ConfigError:
        config_file = None
        config_pending = True

    parser = argparse.ArgumentParser(add_help=False)
    parser.set_defaults(config=config_file, config_pending=config_pending)
    paths = parser.add_argument("arguments", nargs=argparse.REMAINDER)
    paths.completer = complete_paths
    argcomplete.autocomplete(parser, always_complete_options=False)
