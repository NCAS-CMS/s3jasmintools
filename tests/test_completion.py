"""
Tests for shell completion.
"""

import json
import os
import shutil
import subprocess
import sys
from unittest.mock import Mock

import argcomplete
import boto3
from botocore.exceptions import EndpointConnectionError
import pytest

from s3jasmintools.completion import complete_aliases, complete_remote


@pytest.fixture
def config_file(tmp_path):
    """
    Create a MinIO configuration for completion tests.
    """

    path = tmp_path / "config.json"
    path.write_text(
        json.dumps(
            {
                "aliases": {
                    "jasmin": {
                        "url": "https://objects.example.org",
                        "accessKey": "access",
                        "secretKey": "secret",
                    },
                    "project": {
                        "url": "https://other.example.org",
                        "accessKey": "other-access",
                        "secretKey": "other-secret",
                    },
                }
            }
        ),
        encoding="utf-8",
    )
    return str(path)


def test_alias_completion():
    """
    Matching aliases should be returned with trailing slashes.
    """

    assert complete_aliases(["project", "jasmin"], "ja") == ["jasmin/"]


def test_bucket_completion(config_file, monkeypatch):
    """
    Bucket completion queries the selected endpoint once and filters names.
    """

    client = Mock()
    client.list_buckets.return_value = {
        "Buckets": [{"Name": "data"}, {"Name": "draft"}, {"Name": "other"}]
    }
    create_client = Mock(return_value=client)
    monkeypatch.setattr(boto3, "client", create_client)

    assert complete_remote("jasmin/d", config_file) == ["jasmin/data/", "jasmin/draft/"]
    client.list_buckets.assert_called_once_with()
    assert create_client.call_args.kwargs["endpoint_url"] == "https://objects.example.org"
    assert create_client.call_args.kwargs["aws_access_key_id"] == "access"
    assert create_client.call_args.kwargs["aws_secret_access_key"] == "secret"
    config = create_client.call_args.kwargs["config"]
    assert config.connect_timeout == 1
    assert config.read_timeout == 2
    assert config.retries["total_max_attempts"] == 1


def test_object_completion(config_file, monkeypatch):
    """
    Object completion preserves prefixes and combines files and directories.
    """

    client = Mock()
    client.list_objects_v2.return_value = {
        "Contents": [{"Key": "data/file name.nc"}],
        "CommonPrefixes": [{"Prefix": "data/folder/"}],
    }
    monkeypatch.setattr(boto3, "client", Mock(return_value=client))

    assert complete_remote("project/bucket/data/f", config_file) == [
        "project/bucket/data/file name.nc",
        "project/bucket/data/folder/",
    ]
    client.list_objects_v2.assert_called_once_with(
        Bucket="bucket", Prefix="data/f", Delimiter="/", MaxKeys=1000
    )


def test_unknown_alias_does_not_query_s3(config_file, monkeypatch):
    """
    Unknown aliases should not result in network requests.
    """

    create_client = Mock()
    monkeypatch.setattr(boto3, "client", create_client)
    assert complete_remote("unknown/bucket/", config_file) == []
    create_client.assert_not_called()


def test_network_failure_does_not_expose_details(config_file, monkeypatch):
    """
    Network errors should be reported without exposing endpoint details.
    """

    client = Mock()
    client.list_buckets.side_effect = EndpointConnectionError(
        endpoint_url="https://secret.example.org"
    )
    monkeypatch.setattr(boto3, "client", Mock(return_value=client))
    warn = Mock()
    monkeypatch.setattr(argcomplete, "warn", warn)

    assert complete_remote("jasmin/", config_file) == []
    warn.assert_called_once_with("s3j completion: unable to query the S3 endpoint")


def test_invalid_config_warns_without_credentials(config_file, monkeypatch):
    """
    Invalid alias configuration reports a generic completion warning.
    """

    with open(config_file, encoding="utf-8") as handle:
        config = json.load(handle)
    del config["aliases"]["jasmin"]["secretKey"]
    with open(config_file, "w", encoding="utf-8") as handle:
        json.dump(config, handle)
    warn = Mock()
    monkeypatch.setattr(argcomplete, "warn", warn)

    assert complete_remote("jasmin/", config_file) == []
    warn.assert_called_once_with(
        "s3j completion: unable to read or validate MinIO configuration"
    )


@pytest.mark.parametrize(
    "command",
    [
        "s3j ls ja",
        "s3j --config {config} ls ja",
        "s3j ls --config {config} ja",
        "s3j --numworkers 10 cp --flatten ./file ja",
    ],
)
def test_argcomplete_protocol(config_file, tmp_path, command):
    """
    Shell completion reaches the path completer with native options present.
    """

    line = command.format(config=config_file)
    output = tmp_path / "completions"
    env = os.environ.copy()
    env.update(
        {
            "S3J_CONFIG": str(tmp_path / "missing.json")
            if "--config" in line
            else config_file,
            "_ARGCOMPLETE": "1",
            "_ARGCOMPLETE_STDOUT_FILENAME": str(output),
            "COMP_LINE": line,
            "COMP_POINT": str(len(line)),
        }
    )
    process = subprocess.run(
        [sys.executable, "-c", "from s3jasmintools.cli import main; main()"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert process.returncode == 0, process.stderr
    assert "jasmin/" in output.read_text(encoding="utf-8").split("\v")


def test_bash_registration_completes_alias(config_file):
    """
    The documented Bash registration invokes the installed entry point.
    """

    if not shutil.which("s3j") or not shutil.which("register-python-argcomplete"):
        pytest.skip("installed entry point and argcomplete registration are required")
    env = os.environ.copy()
    env["S3J_CONFIG"] = config_file
    script = """
eval "$(register-python-argcomplete s3j)"
COMP_LINE='s3j ls ja'
COMP_POINT=${#COMP_LINE}
COMP_TYPE=9
_python_argcomplete s3j
printf '%s\\n' "${COMPREPLY[@]}"
"""
    process = subprocess.run(
        ["bash", "-c", script], env=env, capture_output=True, text=True, check=False
    )
    assert process.returncode == 0, process.stderr
    assert "jasmin/" in process.stdout.splitlines()


def test_quoted_config_path_in_completion(config_file, tmp_path):
    """
    Shell-quoted paths with spaces select the requested configuration.
    """

    config_with_spaces = tmp_path / "my config.json"
    with open(config_file, encoding="utf-8") as handle:
        config_with_spaces.write_text(handle.read(), encoding="utf-8")
    line = f"s3j ls --config '{config_with_spaces}' ja"
    output = tmp_path / "completions"
    env = os.environ.copy()
    env.update(
        {
            "S3J_CONFIG": str(tmp_path / "missing.json"),
            "_ARGCOMPLETE": "1",
            "_ARGCOMPLETE_STDOUT_FILENAME": str(output),
            "COMP_LINE": line,
            "COMP_POINT": str(len(line)),
        }
    )
    process = subprocess.run(
        [sys.executable, "-c", "from s3jasmintools.cli import main; main()"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert process.returncode == 0, process.stderr
    assert "jasmin/" in output.read_text(encoding="utf-8").split("\v")


def test_config_argument_completes_files_not_aliases(config_file, tmp_path):
    """
    Completing a config filename should not suggest an endpoint alias.
    """

    (tmp_path / "jasmin-config.json").write_text("{}", encoding="utf-8")
    line = "s3j ls --config ja"
    output = tmp_path / "completions"
    env = os.environ.copy()
    env.update(
        {
            "S3J_CONFIG": config_file,
            "_ARGCOMPLETE": "1",
            "_ARGCOMPLETE_STDOUT_FILENAME": str(output),
            "COMP_LINE": line,
            "COMP_POINT": str(len(line)),
        }
    )
    process = subprocess.run(
        [sys.executable, "-c", "from s3jasmintools.cli import main; main()"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert process.returncode == 0, process.stderr
    completions = output.read_text(encoding="utf-8").split("\v")
    assert "jasmin/" not in completions
    assert any(item.startswith("jasmin-config.json") for item in completions)


def test_argcomplete_protocol_quotes_object_names(config_file, tmp_path):
    """
    Real argcomplete output should quote spaces in remote object names.
    """

    line = "s3j cp jasmin/bucket/data/fi"
    output = tmp_path / "completions"
    env = os.environ.copy()
    env.update(
        {
            "S3J_CONFIG": config_file,
            "_ARGCOMPLETE": "1",
            "_ARGCOMPLETE_STDOUT_FILENAME": str(output),
            "_ARGCOMPLETE_SHELL": "bash",
            "COMP_LINE": line,
            "COMP_POINT": str(len(line)),
        }
    )
    script = """
from unittest.mock import Mock, patch
from s3jasmintools.cli import main
client = Mock()
client.list_objects_v2.return_value = {"Contents": [{"Key": "data/file name.nc"}]}
with patch("boto3.client", return_value=client):
    main()
"""
    process = subprocess.run(
        [sys.executable, "-c", script],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert process.returncode == 0, process.stderr
    assert output.read_text(encoding="utf-8") == r"jasmin/bucket/data/file\ name.nc "


def test_normal_help_does_not_import_completion_dependencies():
    """
    Normal CLI use should not load optional completion packages.
    """

    process = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; from s3jasmintools.cli import main; "
            "main(['--help']); "
            "assert 'argcomplete' not in sys.modules and 'boto3' not in sys.modules",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert process.returncode == 0, process.stderr
