"""
Tests for remote path translation.
"""

import pytest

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
        ("jasmin/", "s3://"),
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
