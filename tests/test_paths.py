"""
Tests for remote path translation.
"""

from unittest.mock import Mock

import pytest

from s3jasmintools import cli
from s3jasmintools.config import Endpoint
from s3jasmintools.paths import PathError, resolve_paths


@pytest.fixture
def aliases():
    """
    Return a small endpoint alias dictionary.
    """

    return {
        "jasmin": Endpoint("jasmin", "https://jasmin", "access", "secret"),
        "project": Endpoint("project", "https://project", "access", "secret"),
    }


@pytest.mark.parametrize(
    ("argument", "expected"),
    [
        ("jasmin/mybucket/", "s3://mybucket/"),
        ("jasmin/mybucket/data/file.nc", "s3://mybucket/data/file.nc"),
        ("jasmin/mybucket/a b/*.nc", "s3://mybucket/a b/*.nc"),
        ("jasmin/mybucket/a[b]#1?.nc", "s3://mybucket/a[b]#1?.nc"),
    ],
)
def test_alias_path_translation(aliases, argument, expected):
    """
    Alias paths should translate while preserving keys and wildcards.
    """

    resolution = resolve_paths(["ls", argument], aliases)
    assert resolution.arguments == ["ls", expected]


@pytest.mark.parametrize(
    ("arguments", "expected"),
    [
        (["ls", "jasmin/"], ["ls"]),
        (["ls", "jasmin"], ["ls"]),
        (["--json", "ls", "jasmin/"], ["--json", "ls"]),
        (
            ["--profile", "work", "ls", "--humanize", "jasmin/"],
            ["--profile", "work", "ls", "--humanize"],
        ),
        (["ls", "--exclude", "tmp*", "jasmin/"], ["ls", "--exclude", "tmp*"]),
        (["ls", "jasmin/", "--humanize"], ["ls", "--humanize"]),
    ],
)
def test_listing_endpoint_lists_buckets(aliases, arguments, expected):
    """
    Listing an endpoint should select it without passing an empty S3 URL.
    """

    resolution = resolve_paths(arguments, aliases)
    assert resolution.arguments == expected
    assert resolution.endpoint == aliases["jasmin"]
    assert resolution.bucket_listing


@pytest.mark.parametrize(
    ("arguments", "expected"),
    [
        (["cp", "file", "jasmin/"], ["cp", "file", "s3://"]),
        (
            ["--profile", "ls", "cp", "file", "jasmin/"],
            ["--profile", "ls", "cp", "file", "s3://"],
        ),
        (
            ["ls", "--exclude", "jasmin/", "jasmin/bucket/"],
            ["ls", "--exclude", "s3://", "s3://bucket/"],
        ),
    ],
)
def test_endpoint_is_not_removed_from_other_arguments(aliases, arguments, expected):
    """
    Only an ls endpoint target should be omitted.
    """

    assert resolve_paths(arguments, aliases).arguments == expected


def test_endpoint_listing_runs_s5cmd_with_endpoint_credentials(aliases, monkeypatch):
    """
    The CLI runs native bucket listing with the selected endpoint credentials.
    """

    run = Mock(return_value=0)
    monkeypatch.setattr(cli, "read_config", Mock(return_value=aliases))
    monkeypatch.setattr(cli, "run_s5cmd", run)

    assert cli.main(["ls", "jasmin/"]) == 0
    run.assert_called_once_with(
        ["ls", "--humanize"], aliases["jasmin"], bucket_listing=True
    )


def test_local_path_is_preserved(aliases):
    """
    Local paths should not be rewritten.
    """

    resolution = resolve_paths(["cp", "./data/file.nc", "jasmin/bucket/"], aliases)
    assert resolution.arguments[-2:] == ["./data/file.nc", "s3://bucket/"]


def test_multiple_aliases_are_rejected(aliases):
    """
    Cross-endpoint operations should be rejected.
    """

    with pytest.raises(PathError, match="Multiple endpoint aliases"):
        resolve_paths(
            ["cp", "jasmin/a/file", "project/a/file"],
            aliases,
        )


def test_missing_alias_is_rejected(aliases):
    """
    Invocations without a recognizable endpoint should be rejected.
    """

    with pytest.raises(PathError, match="No endpoint alias"):
        resolve_paths(["ls", "bucket"], aliases)
