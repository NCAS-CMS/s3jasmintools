"""
Read and validate MinIO client configuration.
"""

from dataclasses import dataclass
import json
import os
from pathlib import Path


class ConfigError(Exception):
    """
    Raised when MinIO configuration cannot be read or validated.
    """


@dataclass(frozen=True)
class Endpoint:
    """
    Credentials and connection details for a MinIO endpoint alias.
    """

    name: str
    url: str
    access_key: str | None
    secret_key: str | None


def default_config_path() -> Path:
    """
    Return the default MinIO configuration path.
    """

    return Path.home() / ".mc" / "config.json"


def config_path(config_file: str | os.PathLike[str] | None = None) -> Path:
    """
    Resolve an explicit, environment, or default configuration path.
    """

    if config_file is not None:
        return Path(config_file).expanduser()

    environment_path = os.environ.get("S3J_CONFIG")
    if environment_path:
        return Path(environment_path).expanduser()

    return default_config_path()


def read_config(
    config_file: str | os.PathLike[str] | None = None,
) -> dict[str, Endpoint]:
    """
    Read all endpoint aliases from a MinIO configuration file.
    """

    path = config_path(config_file)
    if not path.is_file():
        raise ConfigError(
            f"MinIO configuration not found: {path}\n"
            "Create ~/.mc/config.json or select another file with --config."
        )

    try:
        with path.open("r", encoding="utf-8") as handle:
            document = json.load(handle)
    except json.JSONDecodeError as error:
        raise ConfigError(
            f"Invalid JSON in MinIO configuration {path}: {error.msg}"
        ) from error
    except OSError as error:
        raise ConfigError(
            f"Cannot read MinIO configuration {path}: {error.strerror or error}"
        ) from error

    if not isinstance(document, dict):
        raise ConfigError(f"MinIO configuration {path} must contain a JSON object")

    aliases = document.get("aliases")
    if not isinstance(aliases, dict):
        raise ConfigError(f"MinIO configuration {path} has no valid aliases dictionary")

    endpoints: dict[str, Endpoint] = {}
    for name, values in aliases.items():
        if not isinstance(name, str) or not isinstance(values, dict):
            continue
        endpoints[name] = Endpoint(
            name=name,
            url=values.get("url") if isinstance(values.get("url"), str) else "",
            access_key=values.get("accessKey")
            if isinstance(values.get("accessKey"), str)
            else None,
            secret_key=values.get("secretKey")
            if isinstance(values.get("secretKey"), str)
            else None,
        )

    return endpoints


def get_endpoint(
    aliases: dict[str, Endpoint],
    name: str,
) -> Endpoint:
    """
    Return one alias or raise a useful unknown-alias error.
    """

    try:
        endpoint = aliases[name]
    except KeyError as error:
        available = ", ".join(sorted(aliases)) or "(none)"
        raise ConfigError(
            f"Unknown endpoint alias '{name}'. Available aliases: {available}"
        ) from error

    if not endpoint.url.strip():
        raise ConfigError(f"Endpoint alias '{name}' has no endpoint URL")
    if not endpoint.access_key:
        raise ConfigError(f"Endpoint alias '{name}' has no access key")
    if not endpoint.secret_key:
        raise ConfigError(f"Endpoint alias '{name}' has no secret key")
    return endpoint
