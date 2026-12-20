"""
Tests for endpoint alias completion.
"""

from s3jasmintools.completion import complete_aliases


def test_alias_completion():
    """
    Matching aliases should be returned with trailing slashes.
    """

    assert complete_aliases(["project", "jasmin"], "ja") == ["jasmin/"]
