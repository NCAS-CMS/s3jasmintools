"""
Tests for MinIO configuration reading.
"""

import json

import pytest

from s3jasmintools.config import ConfigError, get_endpoint, read_config


def write_config(tmp_path, aliases):
    """
    Write a MinIO-style configuration fixture.
    """

    path = tmp_path / "config.json"
    path.write_text(json.dumps({"aliases": aliases}), encoding="utf-8")
    return path


def test_read_valid_configuration(tmp_path):
    """
    A complete alias should be read correctly.
    """

    path = write_config(
        tmp_path,
        {
            "jasmin": {
                "url": "https://objects.example.org",
                "accessKey": "access",
                "secretKey": "secret",
            }
        },
    )

    aliases = read_config(path)

    assert aliases["jasmin"].url == "https://objects.example.org"
    assert aliases["jasmin"].access_key == "access"


def test_read_multiple_aliases(tmp_path):
    """
    Multiple aliases should remain independently selectable.
    """

    path = write_config(
        tmp_path,
        {
            "one": {"url": "https://one", "accessKey": "a", "secretKey": "b"},
            "two": {"url": "https://two", "accessKey": "c", "secretKey": "d"},
        },
    )

    assert set(read_config(path)) == {"one", "two"}


def test_unknown_alias(tmp_path):
    """
    Unknown alias lookup should identify available aliases.
    """

    aliases = read_config(
        write_config(
            tmp_path,
            {"jasmin": {"url": "https://one", "accessKey": "a", "secretKey": "b"}},
        )
    )

    with pytest.raises(ConfigError, match="Unknown endpoint alias"):
        get_endpoint(aliases, "missing")


@pytest.mark.parametrize(
    "values",
    [
        {"url": "", "accessKey": "a", "secretKey": "b"},
        {"url": "https://one", "accessKey": "", "secretKey": "b"},
        {"url": "https://one", "accessKey": "a", "secretKey": ""},
    ],
)
def test_missing_alias_fields_are_reported(tmp_path, values):
    """
    Aliases missing required fields should not become usable endpoints.
    """

    path = write_config(tmp_path, {"broken": values})
    endpoints = read_config(path)

    with pytest.raises(ConfigError):
        get_endpoint(endpoints, "broken")


def test_malformed_configuration(tmp_path):
    """
    Invalid JSON should produce a clear configuration error.
    """

    path = tmp_path / "config.json"
    path.write_text("{not json", encoding="utf-8")

    with pytest.raises(ConfigError, match="Invalid JSON"):
        read_config(path)
