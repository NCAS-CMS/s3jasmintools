"""
Resolve MinIO aliases in s5cmd argument lists.
"""

from dataclasses import dataclass

from .config import ConfigError, Endpoint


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

    endpoint_name = endpoint_names[0]
    return Resolution(
        arguments=resolved,
        endpoint=aliases[endpoint_name],
    )
