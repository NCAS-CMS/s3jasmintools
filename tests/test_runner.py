"""
Tests for s5cmd process execution.
"""

from unittest.mock import patch

import pytest

from s3jasmintools.config import Endpoint
from s3jasmintools.runner import RunnerError, build_environment, run_s5cmd


def test_environment_overrides_only_credentials():
    """
    Endpoint credentials should be supplied only through subprocess environment.
    """

    endpoint = Endpoint("jasmin", "https://objects", "access", "secret")
    environment = build_environment(endpoint)

    assert environment["AWS_ACCESS_KEY_ID"] == "access"
    assert environment["AWS_SECRET_ACCESS_KEY"] == "secret"


@patch("s3jasmintools.runner.subprocess.run")
@patch("s3jasmintools.runner.shutil.which", return_value="/usr/bin/s5cmd")
def test_argument_order_and_exit_status(mock_which, mock_run):
    """
    Endpoint and arguments should be ordered correctly and status preserved.
    """

    mock_run.return_value.returncode = 7
    endpoint = Endpoint("jasmin", "https://objects", "access", "secret")

    result = run_s5cmd(["ls", "s3://bucket/"], endpoint)

    assert result == 7
    command = mock_run.call_args.args[0]
    assert command == [
        "/usr/bin/s5cmd",
        "--endpoint-url",
        "https://objects",
        "ls",
        "s3://bucket/",
    ]
    mock_which.assert_called_once_with("s5cmd")


@patch("s3jasmintools.runner.shutil.which", return_value=None)
def test_missing_executable(mock_which):
    """
    A missing s5cmd executable should produce a clear error.
    """

    endpoint = Endpoint("jasmin", "https://objects", "access", "secret")

    with pytest.raises(RunnerError, match="s5cmd was not found"):
        run_s5cmd(["ls", "s3://bucket/"], endpoint)
