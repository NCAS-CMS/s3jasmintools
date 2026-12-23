"""
Tests for bucket and access command-line operations.
"""

import json
from unittest.mock import Mock

from botocore.exceptions import ClientError
import pytest

from s3jasmintools.access_cli import run_access_command
from s3jasmintools.config import Endpoint


def write_config(tmp_path):
    """
    Write two independent endpoint aliases for command tests.
    """

    path = tmp_path / "config.json"
    path.write_text(
        json.dumps(
            {
                "aliases": {
                    "one": {
                        "url": "https://one.example.org",
                        "accessKey": "one-access",
                        "secretKey": "one-secret",
                    },
                    "two": {
                        "url": "https://two.example.org",
                        "accessKey": "two-access",
                        "secretKey": "two-secret",
                    },
                }
            }
        ),
        encoding="utf-8",
    )
    return str(path)


def client_error(code):
    """
    Return a minimal S3 authorization error.
    """

    return ClientError({"Error": {"Code": code, "Message": "denied"}}, "Operation")


def test_dry_run_uses_requested_endpoint_and_does_not_write(
    tmp_path, monkeypatch, capsys
):
    """
    Dry-run uses the selected alias and never changes the bucket policy.
    """

    endpoint = Endpoint("two", "https://two.example.org", "access", "secret")
    client = Mock()
    client.get_bucket_policy.side_effect = client_error("NoSuchBucketPolicy")
    create_client = Mock(return_value=client)
    monkeypatch.setattr(
        "s3jasmintools.access_cli.create_s3_client",
        create_client,
    )

    result = run_access_command(
        [
            "access",
            "anon-read",
            "grant",
            "two/data",
            "--dry-run",
        ],
        write_config(tmp_path),
    )

    assert result == 0
    create_client.assert_called_once()
    assert create_client.call_args.args[0].name == endpoint.name
    client.get_bucket_policy.assert_called_once_with(Bucket="data")
    client.put_bucket_policy.assert_not_called()
    output = capsys.readouterr().out
    assert "s3:ListBucket" in output
    assert "s3:GetObject" in output
    assert "s3:PutObject" not in output


def test_yes_applies_policy_change_without_prompt(tmp_path, monkeypatch, capsys):
    """
    --yes applies the proposed policy and reports success after S3 confirms.
    """

    client = Mock()
    client.get_bucket_policy.side_effect = client_error("NoSuchBucketPolicy")
    monkeypatch.setattr(
        "s3jasmintools.access_cli.create_s3_client",
        Mock(return_value=client),
    )
    monkeypatch.setattr(
        "s3jasmintools.access_cli._confirm_change",
        Mock(side_effect=AssertionError("confirmation should be bypassed")),
    )

    result = run_access_command(
        [
            "access",
            "anon-read",
            "grant",
            "one/data",
            "--yes",
        ],
        write_config(tmp_path),
    )

    assert result == 0
    client.put_bucket_policy.assert_called_once()
    saved = json.loads(client.put_bucket_policy.call_args.kwargs["Policy"])
    assert {
        statement["Action"] for statement in saved["Statement"]
    } == {"s3:ListBucket", "s3:GetObject"}
    assert "applied" in capsys.readouterr().out


def test_declined_confirmation_does_not_change_policy(tmp_path, monkeypatch, capsys):
    """
    Declining the default confirmation leaves the current policy untouched.
    """

    client = Mock()
    client.get_bucket_policy.side_effect = client_error("NoSuchBucketPolicy")
    monkeypatch.setattr(
        "s3jasmintools.access_cli.create_s3_client",
        Mock(return_value=client),
    )
    monkeypatch.setattr(
        "s3jasmintools.access_cli._confirm_change",
        Mock(return_value=False),
    )

    result = run_access_command(
        ["access", "anon-read", "grant", "one/data"],
        write_config(tmp_path),
    )

    assert result == 0
    client.put_bucket_policy.assert_not_called()
    assert "No changes applied." in capsys.readouterr().out


def test_named_user_commands_explain_unconfirmed_principal(
    tmp_path, monkeypatch, capsys
):
    """
    Named-user operations fail explicitly instead of guessing principal syntax.
    """

    create_client = Mock()
    monkeypatch.setattr(
        "s3jasmintools.access_cli.create_s3_client",
        create_client,
    )

    result = run_access_command(
        ["access", "grant", "one/data", "jbloggs"],
        write_config(tmp_path),
    )

    assert result == 2
    create_client.assert_not_called()
    assert "JASMIN context not yet understood" in capsys.readouterr().err


def test_bucket_creation_reports_denied_capability(tmp_path, monkeypatch, capsys):
    """
    Bucket creation leaves authorization to S3 and preserves its denial.
    """

    client = Mock()
    client.create_bucket.side_effect = client_error("AccessDenied")
    monkeypatch.setattr(
        "s3jasmintools.access_cli.create_s3_client",
        Mock(return_value=client),
    )

    result = run_access_command(
        ["bucket", "create", "one/data"],
        write_config(tmp_path),
    )

    assert result == 2
    assert "Access denied" in capsys.readouterr().err


def test_bucket_creation_colours_alias_and_bucket(tmp_path, monkeypatch, capsys):
    """
    Successful bucket creation highlights its alias and bucket on a terminal.
    """

    monkeypatch.setattr("s3jasmintools.access_cli.create_s3_client", Mock())
    monkeypatch.setattr("s3jasmintools.access_cli.create_bucket", Mock())
    monkeypatch.setattr("sys.stdout.isatty", Mock(return_value=True))
    monkeypatch.delenv("NO_COLOR", raising=False)
    assert run_access_command(["bucket", "create", "one/data"], write_config(tmp_path)) == 0
    assert capsys.readouterr().out == (
        "Bucket created: \x1b[36mone\x1b[0m/\x1b[35mdata\x1b[0m\n"
    )


def test_bucket_policy_commands_reject_object_prefix(tmp_path, capsys):
    """
    Access-management targets cannot silently change to object-prefix scope.
    """

    result = run_access_command(
        ["policy", "get", "one/data/prefix"],
        write_config(tmp_path),
    )

    assert result == 2
    assert "object prefixes are not supported" in capsys.readouterr().err


def test_raw_policy_dry_run_does_not_create_client(
    tmp_path, monkeypatch, capsys
):
    """
    A raw-policy dry run validates and displays without an S3 write.
    """

    policy_file = tmp_path / "policy.json"
    policy_file.write_text(
        json.dumps(
            {
                "Version": "2012-10-17",
                "Statement": [
                    {
                        "Effect": "Allow",
                        "Principal": "*",
                        "Action": "s3:GetObject",
                        "Resource": "arn:aws:s3:::data/*",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    create_client = Mock()
    monkeypatch.setattr(
        "s3jasmintools.access_cli.create_s3_client",
        create_client,
    )

    result = run_access_command(
        ["policy", "set", "one/data", str(policy_file), "--dry-run"],
        write_config(tmp_path),
    )

    assert result == 0
    create_client.assert_not_called()
    assert "Proposed change" in capsys.readouterr().out


@pytest.mark.parametrize("target", ["one", "/data", "one/", "one/data/key"])
def test_invalid_bucket_targets_are_rejected(tmp_path, target, capsys):
    """
    Every control-plane command requires exactly one explicit bucket target.
    """

    result = run_access_command(
        ["policy", "get", target],
        write_config(tmp_path),
    )

    assert result == 2
    assert "target" in capsys.readouterr().err.lower()
