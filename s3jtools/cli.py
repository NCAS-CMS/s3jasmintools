"""
Command-line entry point for s3j.
"""

import os
import sys

from .config import ConfigError, get_endpoint, read_config
from .paths import PathError, listing_command, listing_target, resolve_paths
from .more import MoreError
from .runner import RunnerError, run_s5cmd


def wrapper_help() -> str:
    """
    Return concise help for s3j wrapper options.
    """

    return """usage: s3j [--config FILE] <s5cmd arguments>
       s3j [--config FILE] {bucket,access,policy} ...
       s3j [--config FILE] more alias/bucket/key
       s3j [--config FILE] mkdir alias/bucket/folder
       s3j [--config FILE] [--force] rmdir alias/bucket[/folder]

Run s5cmd with endpoint credentials from ~/.mc/config.json.

Remote paths use alias/bucket/key, for example:
  s3j ls jasmin/
  s3j cp local.nc jasmin/mybucket/data.nc

Options:
  --config FILE  Read an alternative MinIO configuration file
  --help         Show this wrapper help

Control-plane commands use endpoint/bucket targets, for example:
  s3j bucket create jasmin/mybucket
  s3j access anon-read grant jasmin/mybucket
  s3j policy get jasmin/mybucket

View remote text, JSON or HDF5/NetCDF4 metadata:
  s3j more jasmin/mybucket/data.nc

Create an empty folder, or remove an empty bucket or folder:
  s3j mkdir jasmin/mybucket/folder
  s3j rmdir jasmin/mybucket/folder
  s3j --force rmdir jasmin/mybucket/folder

All other arguments and options are passed to s5cmd.
"""


def extract_config_argument(arguments: list[str]) -> tuple[list[str], str | None]:
    """
    Extract only wrapper-owned --config arguments.
    """

    remaining: list[str] = []
    config_file = None
    index = 0

    while index < len(arguments):
        argument = arguments[index]
        if argument == "--config":
            if index + 1 >= len(arguments):
                raise ConfigError("--config requires a configuration file path")
            config_file = arguments[index + 1]
            index += 2
            continue
        if argument.startswith("--config="):
            config_file = argument.split("=", 1)[1]
            if not config_file:
                raise ConfigError("--config requires a configuration file path")
            index += 1
            continue
        remaining.append(argument)
        index += 1

    return remaining, config_file


def main(argv: list[str] | None = None) -> int:
    """
    Process wrapper arguments and dispatch wrapper commands or execute s5cmd.
    """

    if "_ARGCOMPLETE" in os.environ:
        from .completion import start_completion

        start_completion()

    arguments = list(sys.argv[1:] if argv is None else argv)

    if arguments in (["--help"], ["-h"]):
        print(wrapper_help(), end="")
        return 0

    try:
        s5cmd_arguments, config_file = extract_config_argument(arguments)
        if not s5cmd_arguments:
            print(wrapper_help(), end="", file=sys.stderr)
            return 2

        if s5cmd_arguments[0] in {"bucket", "access", "policy"}:
            from .access_cli import run_access_command

            return run_access_command(s5cmd_arguments, config_file)

        if s5cmd_arguments[0] == "more":
            from .more import run_more_command

            return run_more_command(s5cmd_arguments, config_file)

        if s5cmd_arguments[0] == "mkdir":
            from .mkdir import run_mkdir_command

            return run_mkdir_command(s5cmd_arguments[1:], config_file)

        if s5cmd_arguments[0] == "rmdir":
            from .rmdir import run_rmdir_command

            return run_rmdir_command(s5cmd_arguments[1:], config_file)
        if s5cmd_arguments[:2] == ["--force", "rmdir"]:
            from .rmdir import run_rmdir_command

            return run_rmdir_command(["--force", *s5cmd_arguments[2:]], config_file)

        from .listing import du_help, extract_recursive, prepare_listing, prepare_size_options

        s5cmd_arguments, recursive = extract_recursive(s5cmd_arguments)
        if any(argument in ("--help", "-h") for argument in s5cmd_arguments):
            from .runner import run_s5cmd_help

            try:
                command = listing_command(s5cmd_arguments)
                if command is not None and command[0] == "du":
                    print(du_help(), end="")
                    return 0
                if command is not None and command[0] == "ls":
                    print(
                        "s3j ls options:\n"
                        "  -r, --recursive  list folder contents recursively\n"
                        "  --raw-bytes      show exact sizes in bytes\n"
                        "Sizes are human-readable by default in s3j; "
                        "the help below shows s5cmd's defaults.\n",
                        flush=True,
                    )
                return run_s5cmd_help(s5cmd_arguments)
            except RunnerError as error:
                print(f"s3j: error: {error}", file=sys.stderr)
                return 2

        s5cmd_arguments = prepare_size_options(s5cmd_arguments)
        target = listing_target(s5cmd_arguments)
        aliases = read_config(config_file)
        resolution = resolve_paths(s5cmd_arguments, aliases)
        endpoint = get_endpoint(aliases, resolution.endpoint.name)
        if recursive and resolution.bucket_listing:
            raise ConfigError("Recursive listing requires a bucket or folder target")
        arguments = prepare_listing(resolution.arguments, endpoint, recursive=recursive)
        if target is not None and target[0] == "du":
            du_target = s5cmd_arguments[target[1]]
            if du_target.startswith(endpoint.name + "/"):
                return run_s5cmd(
                    arguments,
                    endpoint,
                    bucket_listing=resolution.bucket_listing,
                    du_target=du_target,
                )
        return run_s5cmd(
            arguments,
            endpoint,
            bucket_listing=resolution.bucket_listing,
        )
    except (ConfigError, PathError, RunnerError, MoreError) as error:
        print(f"s3j: error: {error}", file=sys.stderr)
        return 2
