# Disk usage output

`du` displays human-readable sizes by default, using s5cmd's existing
human-readable formatting.
The wrapper replaces the former `--humanize` and `-H` options with
`--raw-bytes` for exact byte counts.
Other `du` options continue to be passed to s5cmd.
