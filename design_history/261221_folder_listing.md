# Folder listing and usage

S3 folders are prefixes rather than POSIX directories.
For `ls` and `du`, a target is treated as a folder when its slash-terminated
prefix contains an object other than the prefix marker itself.
Folder contents take precedence over an object of the same name.
Without descendants, an object remains an object, including a zero-byte object.

The wrapper uses a bounded S3 listing request to detect nonempty prefixes.
It expands buckets and folders to the existing s5cmd operations, so `du` still
lists object metadata rather than downloading object contents.
Explicit wildcards and specific object versions retain their native behavior.
Lookup errors are reported rather than silently changing the interpretation.
Dry runs skip the network lookup and warn when the target is ambiguous.
