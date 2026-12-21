# Bucket listing format

Endpoint-level listings display buckets as `BKT  name/`, aligned with directory
entries in object listings.
This intentionally omits bucket creation dates from the default display.

The wrapper streams and reformats native s5cmd bucket lines for this case only.
JSON and full-path output remain unchanged, as do other s5cmd operations.
