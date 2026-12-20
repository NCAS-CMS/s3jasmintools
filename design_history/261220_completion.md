# Alias-aware shell completion

The existing s5cmd completion supports native S3 URLs but does not understand
MinIO aliases or their credentials.
Its shell integration is tied to s5cmd's own command and completion protocol.

Use optional argcomplete and boto3 dependencies for alias-aware completion.
Normal s3j operations do not import either dependency.
Bucket and object completion uses one read-only S3 request per invocation,
with short timeouts and no retries.
Large object listings may require a longer prefix to narrow the first page.
