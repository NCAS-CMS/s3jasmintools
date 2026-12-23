"""
Resolve bucket and folder targets for listing and disk usage.
"""

import sys

import boto3
from botocore import UNSIGNED
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from .config import ConfigError, Endpoint
from .paths import listing_command, listing_target


def prepare_size_options(arguments: list[str]) -> list[str]:
    """
    Translate wrapper-owned ls and du size formatting to s5cmd options.
    """

    found = listing_command(arguments)
    if found is None:
        return arguments

    command, command_index = found
    result = arguments[:command_index + 1]
    humanize = True
    explicit_humanize = False
    fullpath = False
    index = command_index + 1
    while index < len(arguments):
        argument = arguments[index]
        if argument == "--":
            result.extend(arguments[index:])
            break
        option, equals, value = argument.partition("=")
        if option in {"--humanize", "-H"}:
            if command == "du":
                raise ConfigError(
                    f"{option} has been replaced: sizes are human-readable by default; "
                    "use --raw-bytes for raw bytes"
                )
            if equals and value.lower() not in {"true", "false", "t", "f", "1", "0"}:
                raise ConfigError(f"Invalid value for {option}: {value!r}")
            humanize = not equals or value.lower() in {"true", "t", "1"}
            explicit_humanize = True
        elif option == "--raw-bytes":
            if equals and value.lower() not in {"true", "false", "t", "f", "1", "0"}:
                raise ConfigError(f"Invalid value for --raw-bytes: {value!r}")
            humanize = equals and value.lower() in {"false", "f", "0"}
        else:
            result.append(argument)
            if command == "ls" and option == "--show-fullpath":
                fullpath = not equals or value.lower() not in {"false", "f", "0"}
            if (
                option == "--exclude" or (command == "du" and option == "--version-id")
            ) and not equals:
                index += 1
                if index < len(arguments):
                    result.append(arguments[index])
        index += 1
    native_ls_output = command == "ls" and (
        fullpath or _enabled(_global_options(arguments, command), "--json")
    )
    if humanize and (not native_ls_output or explicit_humanize):
        result.insert(command_index + 1, "--humanize")
    return result


def du_help() -> str:
    """
    Describe the wrapper's du options and output.
    """

    return """usage: s3j du [options] ENDPOINT/BUCKET[/KEY]

Show object count and total size for the supplied alias target.
Sizes are human-readable by default.

Options:
  --raw-bytes         Show total size in bytes
  --group, -g         Group sizes by storage class
  --exclude PATTERN   Exclude objects matching a pattern (may be repeated)
  --all-versions      Include all object versions
  --version-id ID     Use a specific object version
  --help, -h          Show this help
"""


def extract_recursive(arguments: list[str]) -> tuple[list[str], bool]:
    """
    Remove wrapper-owned recursive flags from ls command options.
    """

    found = listing_command(arguments)
    if found is None or found[0] != "ls":
        return arguments, False

    result = arguments[:found[1] + 1]
    recursive = False
    index = found[1] + 1
    while index < len(arguments):
        argument = arguments[index]
        if argument == "--":
            result.extend(arguments[index:])
            break
        option, equals, value = argument.partition("=")
        if option in {"-r", "--recursive"}:
            if equals and value.lower() not in {"true", "false", "t", "f", "1", "0"}:
                raise ConfigError(f"Invalid value for {option}: {value!r}")
            recursive = not equals or value.lower() in {"true", "t", "1"}
        else:
            result.append(argument)
            if option == "--exclude" and not equals and index + 1 < len(arguments):
                index += 1
                result.append(arguments[index])
        index += 1
    return result, recursive


def _global_options(arguments: list[str], command: str) -> dict[str, str]:
    """
    Extract the connection options preceding an s5cmd command.
    """

    values = {
        "--credentials-file", "--endpoint-url", "--log", "--numworkers",
        "--profile", "--request-payer", "--retry-count", "-r",
    }
    options: dict[str, str] = {}
    found = listing_command(arguments)
    if found is None or found[0] != command:
        return options
    index = 0
    while index < found[1]:
        option, equals, value = arguments[index].partition("=")
        if option in values and not equals:
            index += 1
            value = arguments[index]
        options[option] = value if equals or option in values else "true"
        index += 1
    return options


def _enabled(options: dict[str, str], name: str) -> bool:
    """
    Interpret an s5cmd boolean option.
    """

    return name in options and options[name].lower() not in {"false", "0", "f"}


def prepare_listing(
    arguments: list[str], endpoint: Endpoint, *, recursive: bool = False
) -> list[str]:
    """
    Expand buckets and nonempty folder prefixes for ls and du.
    """

    target = listing_target(arguments)
    if target is None:
        return arguments
    command, index = target
    path = arguments[index]
    if not path.startswith("s3://") or any(char in path for char in "*?["):
        return arguments

    bucket, _, key = path[5:].partition("/")
    if not bucket:
        return arguments

    result = arguments.copy()
    if not key:
        result[index] = f"s3://{bucket}/" + (
            "*" if command == "du" or recursive else ""
        )
        return result
    if command == "ls" and path.endswith("/"):
        if recursive:
            result[index] = path + "*"
        return result
    if command == "du" and any(
        arg == "--version-id" or arg.startswith("--version-id=")
        for arg in arguments
    ):
        return arguments

    options = _global_options(arguments, command)
    if _enabled(options, "--dry-run"):
        print(
            "s3j: folder detection skipped during --dry-run; "
            "use a trailing slash for ls or a wildcard for du",
            file=sys.stderr,
        )
        return arguments

    prefix = key if key.endswith("/") else key + "/"
    client_options = {
        "endpoint_url": options.get("--endpoint-url", endpoint.url),
        "aws_access_key_id": endpoint.access_key,
        "aws_secret_access_key": endpoint.secret_key,
        "verify": not _enabled(options, "--no-verify-ssl"),
        "config": Config(
            signature_version=UNSIGNED if _enabled(options, "--no-sign-request") else None,
            connect_timeout=5,
            read_timeout=20,
            retries={"total_max_attempts": 1},
        ),
    }
    request = {"Bucket": bucket, "Prefix": prefix, "MaxKeys": 1}
    if options.get("--request-payer"):
        request["RequestPayer"] = options["--request-payer"]

    version_options = {
        arg.partition("=")[0]: arg.partition("=")[2] if "=" in arg else "true"
        for arg in arguments
        if arg == "--all-versions" or arg.startswith("--all-versions=")
    }
    try:
        client = boto3.client("s3", **client_options)
        if _enabled(version_options, "--all-versions"):
            response = client.list_object_versions(**request, KeyMarker=prefix)
            has_contents = bool(response.get("Versions") or response.get("DeleteMarkers"))
        elif _enabled(options, "--use-list-objects-v1"):
            response = client.list_objects(**request, Marker=prefix)
            has_contents = bool(response.get("Contents"))
        else:
            response = client.list_objects_v2(**request, StartAfter=prefix)
            has_contents = bool(response.get("Contents"))
    except (BotoCoreError, ClientError, OSError, ValueError) as error:
        raise ConfigError(f"Could not check folder contents for {path}: {error}") from error

    if has_contents:
        result[index] = f"s3://{bucket}/{prefix}" + (
            "*" if command == "du" or recursive else ""
        )
    return result
