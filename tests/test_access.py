"""
Tests for safe bucket policy and control-plane operations.
"""

import json
from unittest.mock import Mock

from botocore.exceptions import ClientError, EndpointConnectionError
import pytest

from s3jasmintools.access import (
    AccessError,
    anonymous_read_policy,
    create_bucket,
    edit_anonymous_read_policy,
    get_bucket_policy,
    load_policy_file,
    set_bucket_policy,
    validate_policy,
)


def policy_with_statements(*statements):
    """
    Return a policy document containing the supplied statements.
    """

    return {"Version": "2012-10-17", "Statement": list(statements)}


def client_error(code, message="service message"):
    """
    Return a representative S3 ClientError.
    """

    return ClientError(
        {"Error": {"Code": code, "Message": message}},
        "S3Operation",
    )


def test_anonymous_read_has_only_bucket_list_and_object_read():
    """
    Anonymous read uses explicit read actions and the correct resource ARNs.
    """

    list_statement, object_statement = anonymous_read_policy("data")

    assert list_statement["Action"] == "s3:ListBucket"
    assert list_statement["Resource"] == "arn:aws:s3:::data"
    assert object_statement["Action"] == "s3:GetObject"
    assert object_statement["Resource"] == "arn:aws:s3:::data/*"
    assert all(
        statement["Action"] not in {"s3:PutObject", "s3:DeleteObject", "s3:*"}
        for statement in (list_statement, object_statement)
    )


def test_anonymous_read_grant_is_idempotent():
    """
    Repeated grants neither duplicate statements nor report another change.
    """

    first, changed = edit_anonymous_read_policy(None, "data", grant=True)
    repeated, repeated_changed = edit_anonymous_read_policy(
        first, "data", grant=True
    )

    assert changed
    assert not repeated_changed
    assert repeated == first


def test_grant_and_revoke_preserve_unrelated_statements():
    """
    Anonymous-read changes retain policy statements they do not own.
    """

    unrelated = {
        "Sid": "ProjectReader",
        "Effect": "Allow",
        "Principal": {"AWS": "arn:aws:iam::123456789012:user/reader"},
        "Action": "s3:GetObject",
        "Resource": "arn:aws:s3:::data/reports/*",
    }
    original = policy_with_statements(unrelated)
    granted, grant_changed = edit_anonymous_read_policy(
        original, "data", grant=True
    )
    revoked, revoke_changed = edit_anonymous_read_policy(
        granted, "data", grant=False
    )
    repeated_revoke, repeated_changed = edit_anonymous_read_policy(
        revoked, "data", grant=False
    )

    assert grant_changed
    assert revoke_changed
    assert not repeated_changed
    assert revoked == original
    assert repeated_revoke == original


def test_grant_repairs_duplicate_owned_statements():
    """
    Repeating a partially duplicated grant normalizes its owned statements.
    """

    owned = anonymous_read_policy("data")
    current = policy_with_statements(owned[0], owned[0])

    updated, changed = edit_anonymous_read_policy(current, "data", grant=True)

    assert changed
    assert updated["Statement"] == list(owned)


def test_owned_sid_collision_is_not_overwritten():
    """
    A statement reusing an owned Sid is preserved by refusing the edit.
    """

    collision = {
        "Sid": "S3JAnonymousReadListBucket",
        "Effect": "Allow",
        "Principal": {"AWS": "arn:aws:iam::123456789012:user/owner"},
        "Action": "s3:PutObject",
        "Resource": "arn:aws:s3:::data/*",
    }

    with pytest.raises(AccessError, match="already used by a different statement"):
        edit_anonymous_read_policy(
            policy_with_statements(collision), "data", grant=True
        )


def test_raw_policy_rejects_anonymous_write_actions():
    """
    Raw policy input cannot grant anonymous object writes.
    """

    public_write = policy_with_statements(
        {
            "Effect": "Allow",
            "Principal": "*",
            "Action": ["s3:GetObject", "s3:PutObject"],
            "Resource": "arn:aws:s3:::data/*",
        }
    )

    with pytest.raises(AccessError, match="only s3:ListBucket and s3:GetObject"):
        validate_policy(public_write)


def test_raw_policy_rejects_write_grants_using_not_principal():
    """
    NotPrincipal cannot be used to circumvent the anonymous-write restriction.
    """

    broad_write = policy_with_statements(
        {
            "Effect": "Allow",
            "NotPrincipal": {"AWS": "arn:aws:iam::123456789012:user/blocked"},
            "Action": "s3:PutObject",
            "Resource": "arn:aws:s3:::data/*",
        }
    )

    with pytest.raises(AccessError, match="using NotPrincipal"):
        validate_policy(broad_write)


def test_no_policy_is_distinct_from_access_denied():
    """
    NoSuchBucketPolicy is empty state; denied policy reads remain errors.
    """

    no_policy_client = Mock()
    no_policy_client.get_bucket_policy.side_effect = client_error(
        "NoSuchBucketPolicy"
    )
    assert get_bucket_policy(no_policy_client, "data") is None

    denied_client = Mock()
    denied_client.get_bucket_policy.side_effect = client_error("AccessDenied")
    with pytest.raises(AccessError, match="Access denied.*AccessDenied"):
        get_bucket_policy(denied_client, "data")


def test_endpoint_failure_has_a_network_diagnostic():
    """
    Connection failures remain distinct from authorization failures.
    """

    client = Mock()
    client.create_bucket.side_effect = EndpointConnectionError(
        endpoint_url="https://objects.example.org"
    )

    with pytest.raises(AccessError, match="S3 endpoint/network failure"):
        create_bucket(client, "data")


def test_policy_update_preserves_service_error_after_successful_read():
    """
    A failed policy update is reported even after a successful policy read.
    """

    client = Mock()
    client.get_bucket_policy.return_value = {
        "Policy": json.dumps({"Version": "2012-10-17", "Statement": []})
    }
    assert get_bucket_policy(client, "data") == {
        "Version": "2012-10-17",
        "Statement": [],
    }

    client.put_bucket_policy.side_effect = client_error("AccessDenied")
    with pytest.raises(AccessError, match="Access denied"):
        set_bucket_policy(
            client,
            "data",
            {"Version": "2012-10-17", "Statement": []},
        )


def test_create_bucket_reports_success_and_authorization_failure():
    """
    Bucket creation succeeds through S3 or reports denied capabilities clearly.
    """

    client = Mock()
    create_bucket(client, "data")
    client.create_bucket.assert_called_once_with(Bucket="data")

    client.create_bucket.side_effect = client_error("AccessDenied")
    with pytest.raises(AccessError, match="bucket or policy administration"):
        create_bucket(client, "other")


def test_invalid_policy_file_is_reported(tmp_path):
    """
    Invalid policy JSON is rejected before any S3 request.
    """

    policy_path = tmp_path / "policy.json"
    policy_path.write_text("{bad json", encoding="utf-8")

    with pytest.raises(AccessError, match="Invalid policy JSON"):
        load_policy_file(policy_path)


def test_invalid_principal_response_is_not_reported_as_access_denied():
    """
    Invalid service principals retain a distinct diagnostic from authorization.
    """

    client = Mock()
    client.put_bucket_policy.side_effect = client_error(
        "InvalidPrincipal", "principal not supported"
    )

    with pytest.raises(AccessError, match="rejected the policy or principal"):
        set_bucket_policy(
            client,
            "data",
            {"Version": "2012-10-17", "Statement": []},
        )
