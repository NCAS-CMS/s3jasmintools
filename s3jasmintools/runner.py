"""
Construct and execute s5cmd subprocesses.
"""

import os
import re
import shutil
import subprocess
import sys

from .config import Endpoint


class RunnerError(Exception):
    """
    Raised when s5cmd cannot be prepared or started.
    """


_BUCKET_LINE = re.compile(
    rb"^\d{4}/\d{2}/\d{2} \d{2}:\d{2}:\d{2}  s3://([^\s/]+)(\r?\n)?$"
)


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
    *,
    bucket_listing: bool = False,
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
    preserve_output = any(
        argument == flag
        or (
            argument.startswith(f"{flag}=")
            and argument.split("=", 1)[1]
            not in {"false", "False", "FALSE", "0", "f", "F"}
        )
        for argument in arguments
        for flag in ("--json", "--show-fullpath")
    )
    try:
        if bucket_listing and not preserve_output:
            with subprocess.Popen(
                command,
                env=build_environment(endpoint),
                stdout=subprocess.PIPE,
            ) as process:
                assert process.stdout is not None
                for line in process.stdout:
                    match = _BUCKET_LINE.fullmatch(line)
                    if match is not None:
                        line = (
                            b" " * 34 + b"BKT  " + match[1] + b"/" + (match[2] or b"")
                        )
                    sys.stdout.buffer.write(line)
                    sys.stdout.buffer.flush()
                return process.wait()

        completed = subprocess.run(
            command,
            env=build_environment(endpoint),
            check=False,
        )
        return completed.returncode
    except KeyboardInterrupt:
        return 130
    except OSError as error:
        raise RunnerError(f"Could not run s5cmd: {error}") from error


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
