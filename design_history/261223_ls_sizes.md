# Listing sizes

`ls` now defaults to s5cmd's human-readable object sizes, matching `du`.
Both commands accept `--raw-bytes` to display exact byte counts.
The existing `ls --humanize` and `ls -H` options remain available.
JSON and full-path listing output retain their native defaults.
