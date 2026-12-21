# Recursive listings

The wrapper accepts `-r` and `--recursive` after `ls`.
It expands bucket and folder targets into s5cmd wildcard listings, retaining
the existing prefix detection for ambiguous folder names.
This lists object metadata without downloading object contents.

An endpoint alone is rejected rather than traversing every bucket.
The global s5cmd `-r` option before `ls` remains the retry count.
Explicit wildcard paths and other s5cmd options retain their existing behavior.
