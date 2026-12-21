# Access-control implementation

The control-plane CLI uses the existing ``alias/bucket`` target format and
the credentials already stored in ``~/.mc/config.json``.
The endpoint remains explicit for every bucket or policy operation.

The user selected ``boto3`` as a required dependency.
It is used only when a bucket or policy command runs; the ordinary object path
continues to pass through to ``s5cmd``.

Anonymous-read grants are represented by two stable, owned policy statements:
``s3:ListBucket`` on the bucket ARN and ``s3:GetObject`` on the bucket's
object ARN.
Changes preserve unrelated statements and refuse to overwrite a different
statement that reuses an owned statement identifier.
The tool reads and merges existing policy before an update and fails rather
than falling back to destructive replacement.

Policy changes have dry-run previews and interactive confirmation by default.
Raw ``policy set`` explicitly replaces the complete policy.
The implementation rejects extra anonymous actions in raw policy documents.

Named-user grants are exposed in the CLI but remain unimplemented until the
JASMIN/Ceph principal representation is confirmed.
The client does not infer a user's capability level; S3 responses remain
authoritative.
