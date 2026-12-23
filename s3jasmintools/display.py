"""
Format endpoint aliases and bucket names for interactive output.
"""

import os
from typing import TextIO


def _colour(text: str, code: int, stream: TextIO) -> str:
    """
    Apply an ANSI colour only when the destination is an enabled terminal.
    """

    if not stream.isatty() or os.environ.get("NO_COLOR"):
        return text
    return f"\x1b[{code}m{text}\x1b[0m"


def format_bucket(bucket: str, stream: TextIO) -> str:
    """
    Distinguish a bucket name without colouring its surrounding text.
    """

    return _colour(bucket, 35, stream)


def format_target(target: str, stream: TextIO) -> str:
    """
    Distinguish the alias and bucket in an endpoint/bucket[/key] target.
    """

    alias, separator, remainder = target.partition("/")
    bucket, key_separator, key = remainder.partition("/")
    if not separator or not alias or not bucket:
        return target
    return (
        _colour(alias, 36, stream) + separator + format_bucket(bucket, stream)
        + key_separator + key
    )
