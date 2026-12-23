"""
Command-line interface for bucket and policy control-plane operations.
"""

import argparse
import json
import sys
from typing import Any

from .access import (
    AccessError,
    create_bucket,
    create_s3_client,
    edit_anonymous_read_policy,
    get_bucket_policy,
    load_policy_file,
    named_user_principal,
    set_bucket_policy,
)
from .config import ConfigError, Endpoint, get_endpoint, read_config
from .display import format_target


def build_access_parser() -> argparse.ArgumentParser:
    """
    Create the parser for bucket and policy commands.
    """

    parser = argparse.ArgumentParser(
        prog="s3j",
        description="Manage S3 buckets and bucket access policies.",
    )
    commands = parser.add_subparsers(dest="namespace", required=True)

    bucket = commands.add_parser("bucket", help="Bucket administration")
    bucket_commands = bucket.add_subparsers(dest="bucket_command", required=True)
    bucket_create = bucket_commands.add_parser("create", help="Create a bucket")
    bucket_create.add_argument("target", metavar="ENDPOINT/BUCKET")

    access = commands.add_parser("access", help="Common access grants")
    access_commands = access.add_subparsers(dest="access_command", required=True)
    grant = access_commands.add_parser("grant", help="Grant a named user access")
    grant.add_argument("target", metavar="ENDPOINT/BUCKET")
    grant.add_argument("user")
    _add_policy_safety_options(grant)
    revoke = access_commands.add_parser("revoke", help="Revoke a named user access")
    revoke.add_argument("target", metavar="ENDPOINT/BUCKET")
    revoke.add_argument("user")
    _add_policy_safety_options(revoke)
    anonymous = access_commands.add_parser("anon-read", help="Manage anonymous read")
    anonymous_commands = anonymous.add_subparsers(
        dest="anonymous_command", required=True
    )
    anonymous_grant = anonymous_commands.add_parser(
        "grant", help="Grant anonymous bucket listing and object read"
    )
    anonymous_grant.add_argument("target", metavar="ENDPOINT/BUCKET")
    _add_policy_safety_options(anonymous_grant)
    anonymous_revoke = anonymous_commands.add_parser(
        "revoke", help="Revoke anonymous bucket listing and object read"
    )
    anonymous_revoke.add_argument("target", metavar="ENDPOINT/BUCKET")
    _add_policy_safety_options(anonymous_revoke)

    policy = commands.add_parser("policy", help="Inspect or replace raw policy JSON")
    policy_commands = policy.add_subparsers(dest="policy_command", required=True)
    policy_get = policy_commands.add_parser("get", help="Show the bucket policy")
    policy_get.add_argument("target", metavar="ENDPOINT/BUCKET")
    policy_set = policy_commands.add_parser("set", help="Replace the bucket policy")
    policy_set.add_argument("target", metavar="ENDPOINT/BUCKET")
    policy_set.add_argument("policy_file", metavar="POLICY-FILE")
    _add_policy_safety_options(policy_set)
    return parser


def _add_policy_safety_options(parser: argparse.ArgumentParser) -> None:
    """
    Add dry-run and confirmation controls to policy-changing commands.
    """

    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show the proposed policy without applying it",
    )
    parser.add_argument(
        "-y",
        "--yes",
        action="store_true",
        help="Apply the change without an interactive confirmation",
    )


def parse_bucket_target(
    target: str,
    aliases: dict[str, Endpoint],
) -> tuple[Endpoint, str]:
    """
    Resolve an explicit endpoint/bucket target without accepting object keys.
    """

    if "/" not in target:
        raise AccessError(
            "Target must use endpoint/bucket notation, for example "
            "jasmin/mybucket"
        )
    alias, bucket_path = target.split("/", 1)
    bucket = bucket_path[:-1] if bucket_path.endswith("/") else bucket_path
    if not alias or not bucket or "/" in bucket:
        raise AccessError(
            "Target must identify one bucket as endpoint/bucket; "
            "object prefixes are not supported"
        )
    try:
        endpoint = get_endpoint(aliases, alias)
    except ConfigError as error:
        raise AccessError(str(error)) from error
    return endpoint, bucket


def _confirm_change() -> bool:
    """
    Ask for confirmation before applying a policy change.
    """

    try:
        answer = input("Apply this policy change? [y/N] ")
    except EOFError:
        return False
    return answer.strip().lower() in {"y", "yes"}


def _show_policy(policy: dict[str, Any]) -> None:
    """
    Print a policy document as formatted JSON.
    """

    print(json.dumps(policy, indent=2, sort_keys=True))


def _apply_anonymous_read(
    endpoint: Endpoint,
    bucket: str,
    grant: bool,
    dry_run: bool,
    yes: bool,
) -> None:
    """
    Safely grant or revoke anonymous bucket listing and object reading.
    """

    client = create_s3_client(endpoint)
    existing = get_bucket_policy(client, bucket)
    proposed, changed = edit_anonymous_read_policy(existing, bucket, grant)
    action = "grant" if grant else "revoke"
    if not changed:
        print(f"Anonymous read is already {'granted' if grant else 'revoked'}.")
        return
    print(f"Proposed change: {action} anonymous bucket listing and object read.")
    if dry_run:
        _show_policy(proposed)
        return
    if not yes and not _confirm_change():
        print("No changes applied.")
        return
    set_bucket_policy(
        client,
        bucket,
        proposed,
        reject_anonymous_write=False,
    )
    print(f"Anonymous read {action} applied.")


def _replace_policy(
    endpoint: Endpoint,
    bucket: str,
    policy_file: str,
    dry_run: bool,
    yes: bool,
) -> None:
    """
    Validate, preview, confirm, and replace a complete bucket policy.
    """

    policy = load_policy_file(policy_file)
    print("Proposed change: replace the complete bucket policy.")
    if dry_run:
        _show_policy(policy)
        return
    if not yes and not _confirm_change():
        print("No changes applied.")
        return
    set_bucket_policy(create_s3_client(endpoint), bucket, policy)
    print("Bucket policy replaced.")


def run_access_command(arguments: list[str], config_file: str | None) -> int:
    """
    Run a bucket, access, or policy command using existing endpoint aliases.
    """

    parser = build_access_parser()
    parsed = parser.parse_args(arguments)
    try:
        aliases = read_config(config_file)
        endpoint, bucket = parse_bucket_target(parsed.target, aliases)
        if parsed.namespace == "bucket":
            client = create_s3_client(endpoint)
            create_bucket(client, bucket)
            print(f"Bucket created: {format_target(parsed.target, sys.stdout)}")
        elif parsed.namespace == "policy":
            if parsed.policy_command == "get":
                client = create_s3_client(endpoint)
                policy = get_bucket_policy(client, bucket)
                if policy is None:
                    print("No bucket policy is configured.")
                else:
                    _show_policy(policy)
            else:
                _replace_policy(
                    endpoint,
                    bucket,
                    parsed.policy_file,
                    parsed.dry_run,
                    parsed.yes,
                )
        elif parsed.access_command == "anon-read":
            _apply_anonymous_read(
                endpoint,
                bucket,
                parsed.anonymous_command == "grant",
                parsed.dry_run,
                parsed.yes,
            )
        else:
            named_user_principal(parsed.user)
    except (AccessError, ConfigError, NotImplementedError) as error:
        print(f"s3j: error: {error}", file=sys.stderr)
        return 2
    return 0
