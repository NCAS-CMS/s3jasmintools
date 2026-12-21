"""
Bucket and bucket-policy operations for the S3 control plane.
"""

import json
from pathlib import Path
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from .config import Endpoint

POLICY_VERSION = "2012-10-17"
ANONYMOUS_READ_ACTIONS = {"s3:GetObject", "s3:ListBucket"}


class AccessError(Exception):
    """
    Raised when an S3 control-plane operation cannot be completed safely.
    """


def create_s3_client(endpoint: Endpoint) -> Any:
    """
    Create a boto3 S3 client using the selected MinIO alias credentials.
    """

    return boto3.client(
        "s3",
        endpoint_url=endpoint.url,
        aws_access_key_id=endpoint.access_key,
        aws_secret_access_key=endpoint.secret_key,
        config=Config(
            connect_timeout=5,
            read_timeout=20,
            retries={"total_max_attempts": 1},
        ),
    )


def bucket_arn(bucket: str) -> str:
    """
    Return the S3 bucket ARN used by bucket-level policy statements.
    """

    return f"arn:aws:s3:::{bucket}"


def empty_policy() -> dict[str, Any]:
    """
    Return a valid empty S3 bucket-policy document.
    """

    return {"Version": POLICY_VERSION, "Statement": []}


def validate_policy(
    policy: Any,
    reject_anonymous_write: bool = True,
) -> dict[str, Any]:
    """
    Validate the policy document shape and reject anonymous write grants.
    """

    if not isinstance(policy, dict):
        raise AccessError("A bucket policy must be a JSON object")
    if policy.get("Version") not in ("2008-10-17", POLICY_VERSION):
        raise AccessError("A bucket policy must use a supported Version")

    statements = policy.get("Statement")
    if isinstance(statements, dict):
        statement_list = [statements]
    elif isinstance(statements, list) and all(
        isinstance(statement, dict) for statement in statements
    ):
        statement_list = statements
    else:
        raise AccessError("A bucket policy must include valid Statement entries")

    for statement in statement_list:
        if statement.get("Effect") != "Allow":
            continue
        actions = statement.get("Action")
        action_list = [actions] if isinstance(actions, str) else actions
        if not isinstance(action_list, list) or not all(
            isinstance(action, str) for action in action_list
        ):
            raise AccessError(
                "Anonymous Allow statements must use explicit S3 actions"
            )
        forbidden = set(action_list) - ANONYMOUS_READ_ACTIONS
        if (
            reject_anonymous_write
            and statement.get("NotPrincipal") is not None
            and forbidden
        ):
            raise AccessError(
                "Allow statements using NotPrincipal may not grant actions "
                "outside s3:ListBucket and s3:GetObject"
            )
        if not _is_anonymous(statement.get("Principal")):
            continue
        if reject_anonymous_write and forbidden:
            raise AccessError(
                "Anonymous Allow statements may contain only "
                "s3:ListBucket and s3:GetObject; rejected actions: "
                + ", ".join(sorted(forbidden))
            )

    try:
        json.dumps(policy, allow_nan=False)
    except (TypeError, ValueError) as error:
        raise AccessError(f"Bucket policy is not valid JSON data: {error}") from error
    return policy


def _is_anonymous(principal: Any) -> bool:
    """
    Return whether a policy principal grants access to anonymous callers.
    """

    if principal == "*":
        return True
    if isinstance(principal, dict):
        aws_principals = principal.get("AWS")
        return aws_principals == "*" or (
            isinstance(aws_principals, list) and "*" in aws_principals
        )
    return isinstance(principal, list) and "*" in principal


def _client_error(error: ClientError) -> AccessError:
    """
    Translate common S3 error codes without discarding service diagnostics.
    """

    response = error.response
    details = response.get("Error", {})
    code = str(details.get("Code", "Unknown"))
    message = str(details.get("Message", ""))
    if code in {"AccessDenied", "AccessDeniedException", "403"}:
        explanation = (
            "Access denied; this credential may lack bucket or policy "
            "administration permission"
        )
    elif code in {"NoSuchBucket", "404"}:
        explanation = "The bucket does not exist"
    elif code in {"BucketAlreadyExists", "BucketAlreadyOwnedByYou"}:
        explanation = "The bucket already exists"
    elif code in {"InvalidPrincipal", "MalformedPolicy", "MalformedPolicyDocument"}:
        explanation = "The service rejected the policy or principal"
    else:
        explanation = "S3 request failed"
    suffix = f" ({code})"
    if message:
        suffix += f": {message}"
    return AccessError(f"{explanation}{suffix}")


def _call_s3(operation: Any, **kwargs: Any) -> dict[str, Any]:
    """
    Call an S3 client operation and provide actionable service errors.
    """

    try:
        return operation(**kwargs)
    except ClientError as error:
        raise _client_error(error) from error
    except BotoCoreError as error:
        raise AccessError(f"S3 endpoint/network failure: {error}") from error


def create_bucket(client: Any, bucket: str) -> None:
    """
    Create a bucket and report service-side authorization failures.
    """

    _call_s3(client.create_bucket, Bucket=bucket)


def get_bucket_policy(client: Any, bucket: str) -> dict[str, Any] | None:
    """
    Return the validated bucket policy, or None when no policy is configured.
    """

    try:
        response = client.get_bucket_policy(Bucket=bucket)
    except ClientError as error:
        code = str(error.response.get("Error", {}).get("Code", ""))
        if code == "NoSuchBucketPolicy":
            return None
        raise _client_error(error) from error
    except BotoCoreError as error:
        raise AccessError(f"S3 endpoint/network failure: {error}") from error

    policy_text = response.get("Policy")
    try:
        parsed = json.loads(policy_text)
    except (TypeError, json.JSONDecodeError) as error:
        raise AccessError("The service returned an invalid bucket policy") from error
    return validate_policy(parsed, reject_anonymous_write=False)


def load_policy_file(policy_file: str | Path) -> dict[str, Any]:
    """
    Load and validate a JSON bucket policy from a file.
    """

    try:
        with Path(policy_file).expanduser().open("r", encoding="utf-8") as handle:
            policy = json.load(handle)
    except json.JSONDecodeError as error:
        raise AccessError(
            f"Invalid policy JSON: {error.msg} at line {error.lineno}"
        ) from error
    except OSError as error:
        raise AccessError(f"Cannot read policy file: {error}") from error
    return validate_policy(policy)


def set_bucket_policy(
    client: Any,
    bucket: str,
    policy: dict[str, Any],
    reject_anonymous_write: bool = True,
) -> None:
    """
    Validate and apply a complete bucket-policy document.
    """

    validated = validate_policy(
        policy,
        reject_anonymous_write=reject_anonymous_write,
    )
    encoded = json.dumps(validated, separators=(",", ":"), sort_keys=True)
    _call_s3(client.put_bucket_policy, Bucket=bucket, Policy=encoded)


def anonymous_read_policy(bucket: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """
    Return the two narrowly scoped statements for anonymous bucket read.
    """

    arn = bucket_arn(bucket)
    return (
        {
            "Sid": "S3JAnonymousReadListBucket",
            "Effect": "Allow",
            "Principal": "*",
            "Action": "s3:ListBucket",
            "Resource": arn,
        },
        {
            "Sid": "S3JAnonymousReadObjects",
            "Effect": "Allow",
            "Principal": "*",
            "Action": "s3:GetObject",
            "Resource": f"{arn}/*",
        },
    )


def edit_anonymous_read_policy(
    policy: dict[str, Any] | None,
    bucket: str,
    grant: bool,
) -> tuple[dict[str, Any], bool]:
    """
    Add or remove only statements owned by the anonymous-read operation.
    """

    document = (
        empty_policy()
        if policy is None
        else validate_policy(policy, reject_anonymous_write=False)
    )
    original_statements = document.get("Statement", [])
    statements = (
        [original_statements]
        if isinstance(original_statements, dict)
        else list(original_statements)
    )
    owned_statements = anonymous_read_policy(bucket)
    owned_sids = {owned["Sid"] for owned in owned_statements}
    existing_owned = [
        statement for statement in statements if statement.get("Sid") in owned_sids
    ]
    for existing in existing_owned:
        expected = next(
            item for item in owned_statements if item["Sid"] == existing["Sid"]
        )
        if existing != expected:
            raise AccessError(
                f"Policy statement identifier {existing['Sid']} is already used "
                "by a different statement; refusing to modify it"
            )

    unrelated = [
        statement for statement in statements if statement.get("Sid") not in owned_sids
    ]
    if grant:
        changed = any(
            sum(statement.get("Sid") == sid for statement in existing_owned) != 1
            for sid in owned_sids
        )
        statements = unrelated + list(owned_statements)
    else:
        changed = bool(existing_owned)
        statements = unrelated

    updated = {**document, "Version": document.get("Version", POLICY_VERSION)}
    updated["Statement"] = statements
    return validate_policy(updated, reject_anonymous_write=False), changed


def named_user_principal(username: str) -> dict[str, Any]:
    """
    Reserve named-user policy mapping until JASMIN semantics are confirmed.
    """

    raise NotImplementedError(
        "JASMIN context not yet understood: the supported S3 Principal "
        "representation for a JASMIN username must be confirmed"
    )
