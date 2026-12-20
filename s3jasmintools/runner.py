"""
Construct and execute s5cmd subprocesses.
"""

import os
import shutil
import subprocess

from .config import Endpoint


class RunnerError(Exception):
    """
    Raised when s5cmd cannot be prepared or started.
    """


def build_environment(endpoint: Endpoint) -> dict[str, str]:
    """
    Build a subprocess environment with endpoint credentials.
    """

    environment = os.environ.copy()
    environment["AWS_ACCESS_KEY_ID"] = endpoint.access_key or ""
    environment["AWS_SECRET_ACCESS_KEY"] = endpoint.secret_key or ""
    return environment


def run_s5cmd(
    arguments: list[str],
    endpoint: Endpoint,
) -> int:
    """
    Execute s5cmd and return or forward its exit status.
    """

    executable = shutil.which("s5cmd")
    if executable is None:
        raise RunnerError(
            "s5cmd was not found on PATH.\n"
            "Install s5cmd and ensure the s5cmd executable is available."
        )

    command = [
        executable,
        "--endpoint-url",
        endpoint.url,
        *arguments,
    ]
    try:
        completed = subprocess.run(
            command,
            env=build_environment(endpoint),
            check=False,
        )
        return completed.returncode
    except KeyboardInterrupt:
        return 130
    except OSError as error:
        raise RunnerError(f"Could not start s5cmd: {error}") from error


def run_s5cmd_help(arguments: list[str]) -> int:
    """
    Execute s5cmd help without requiring endpoint configuration.
    """

    executable = shutil.which("s5cmd")
    if executable is None:
        raise RunnerError(
            "s5cmd was not found on PATH.\n"
            "Install s5cmd and ensure the s5cmd executable is available."
        )

    try:
        completed = subprocess.run(
            [executable, *arguments],
            env=os.environ.copy(),
            check=False,
        )
        return completed.returncode
    except KeyboardInterrupt:
        return 130
    except OSError as error:
        raise RunnerError(f"Could not start s5cmd: {error}") from error
