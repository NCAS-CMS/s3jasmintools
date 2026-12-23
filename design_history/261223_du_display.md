# Disk usage display

Text output for `du` displays the original alias target rather than s5cmd's
rewritten `s3://` path, which does not identify the selected endpoint.
It separates the human-readable unit from the number, for example `744.4 Gbytes`.
Grouped output and exact byte counts retain their native values.
JSON output remains unchanged for interoperability.
