"""
Resolve MinIO aliases in s5cmd argument lists.
"""

from dataclasses import dataclass

from .config import ConfigError, Endpoint, get_endpoint


class PathError(ConfigError):
    """
    Raised when a command contains invalid or ambiguous endpoint paths.
    """


@dataclass(frozen=True)
class Resolution:
    """
    The translated s5cmd arguments and selected endpoint.
    """

    arguments: list[str]
    endpoint: Endpoint
    bucket_listing: bool = False


def parse_directory_target(
    target: str, aliases: dict[str, Endpoint]
) -> tuple[Endpoint, str, str]:
    """
    Resolve an endpoint, bucket, and optional literal folder prefix.
    """

    parts = target.split("/", 2)
    if len(parts) < 2 or not parts[0] or not parts[1]:
        raise PathError("Target must use endpoint/bucket[/folder] notation")
    endpoint = get_endpoint(aliases, parts[0])
    bucket = parts[1]
    key = parts[2] if len(parts) == 3 else ""
    prefix = key if not key or key.endswith("/") else key + "/"
    return endpoint, bucket, prefix


def listing_command(arguments: list[str]) -> tuple[str, int] | None:
    """
    Find an ls or du command after its global options.
    """

    global_values = {
        "--credentials-file", "--endpoint-url", "--log", "--numworkers",
        "--profile", "--request-payer", "--retry-count", "-r",
    }
    global_flags = {
        "--dry-run", "--json", "--no-sign-request", "--no-verify-ssl",
        "--stat", "--use-list-objects-v1",
    }
    index = 0
    while index < len(arguments) and arguments[index].startswith("-"):
        option, equals, _ = arguments[index].partition("=")
        if option in global_values:
            index += 1 if equals else 2
        elif option in global_flags:
            index += 1
        else:
            return None

    if index >= len(arguments) or arguments[index] not in {"ls", "du"}:
        return None

    return arguments[index], index


def listing_target(arguments: list[str]) -> tuple[str, int] | None:
    """
    Find the sole ls or du target while distinguishing it from option values.
    """

    found = listing_command(arguments)
    if found is None:
        return None
    command, index = found
    ls_flags = {
        "--etag", "-e", "--humanize", "-H", "--storage-class", "-s",
        "--all-versions", "--show-fullpath",
    }
    du_flags = {"--group", "-g", "--humanize", "-H", "--all-versions"}
    flags = ls_flags if command == "ls" else du_flags
    targets = []
    index += 1
    while index < len(arguments):
        argument = arguments[index]
        if argument == "--":
            targets.extend(range(index + 1, len(arguments)))
            break
        option, equals, _ = argument.partition("=")
        if option == "--exclude" or (command == "du" and option == "--version-id"):
            index += 1 if equals else 2
        elif option in flags:
            index += 1
        elif argument.startswith("-"):
            return None
        else:
            targets.append(index)
            index += 1

    return (command, targets[0]) if len(targets) == 1 else None


def resolve_paths(
    arguments: list[str],
    aliases: dict[str, Endpoint],
) -> Resolution:
    """
    Translate alias-prefixed paths and reject cross-alias operations.
    """

    resolved: list[str] = []
    endpoint_names: list[str] = []

    for argument in arguments:
        if argument.startswith("-"):
            resolved.append(argument)
            continue

        matching_alias = None
        if "/" in argument:
            first_segment = argument.split("/", 1)[0]
            if first_segment in aliases:
                matching_alias = first_segment
        elif argument in aliases:
            matching_alias = argument

        if matching_alias is None:
            resolved.append(argument)
            continue

        if matching_alias not in endpoint_names:
            endpoint_names.append(matching_alias)

        suffix = argument[len(matching_alias):]
        if suffix.startswith("/"):
            suffix = suffix[1:]

        if suffix:
            resolved.append(f"s3://{suffix}")
        else:
            resolved.append("s3://")

    if not endpoint_names:
        raise PathError(
            "No endpoint alias was found in the command arguments.\n"
            "Remote paths must use alias/bucket/key notation, for example "
            "jasmin/mybucket/key."
        )

    if len(endpoint_names) > 1:
        names = ", ".join(endpoint_names)
        raise PathError(
            f"Multiple endpoint aliases were found in one invocation: {names}. "
            "Use one endpoint alias per s3j command."
        )

    target = listing_target(arguments)
    target_index = target[1] if target is not None and target[0] == "ls" else None
    bucket_listing = target_index is not None and resolved[target_index] == "s3://"
    if bucket_listing and target_index is not None:
        del resolved[target_index]

    endpoint_name = endpoint_names[0]
    return Resolution(
        arguments=resolved,
        endpoint=aliases[endpoint_name],
        bucket_listing=bucket_listing,
    )
