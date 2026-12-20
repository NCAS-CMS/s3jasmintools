"""
Read-only shell completion support.

Dynamic bucket and object completion is intentionally not implemented in
the first release. The alias portion is kept separate for later integration.
"""

from collections.abc import Iterable


def complete_aliases(
    aliases: Iterable[str],
    prefix: str,
) -> list[str]:
    """
    Return matching endpoint aliases with a trailing slash.
    """

    return [
        f"{name}/"
        for name in sorted(aliases)
        if name.startswith(prefix)
    ]
