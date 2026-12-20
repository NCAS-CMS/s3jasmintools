# Design: MinIO-compatible frontend for s5cmd

## 1. Objective

Implement a lightweight Python command-line frontend for [s5cmd](https://github.com/peak/s5cmd).

The frontend should provide a familiar user experience for people currently using MinIO's `mc` command-line tool, particularly with respect to:

- Reusing the existing MinIO client configuration file.
- Using named endpoint aliases.
- Referring to buckets and objects using the familiar `alias/bucket/key` notation.
- Avoiding the need to configure AWS credentials profiles or endpoint URLs separately.
- Retaining the performance and functionality of s5cmd for object operations.
- Supporting shell tab completion of endpoint names, buckets and object prefixes.

This is intended to be a thin compatibility layer, not a reimplementation of either `mc` or s5cmd.

The primary motivation is to make migration from MinIO tooling to Ceph S3-compatible object storage straightforward.

We intend that the ocmmand line tool should use s3j for the executable.

## 2. Basic design principles

1. **s5cmd performs the actual object-store operations.** Do not reimplement object transfer, listing or synchronisation functionality in Python.
2. **Reuse MinIO configuration.** Do not introduce a new configuration format or require users to migrate credentials.
3. **Preserve named endpoints.** Users should continue to refer to independent object-store tenancies using their existing MinIO aliases.
4. **Keep the interface simple.** The frontend should accept native s5cmd commands and arguments wherever practical.
5. **Avoid unnecessary dependencies.** The implementation should be small and maintainable.
6. **Never expose credentials.** Credentials must not appear in command-line arguments, logs or error messages.

## 3. Configuration

### 3.1 Configuration location

Use the existing MinIO configuration file:

    ~/.mc/config.json

The expected structure is the standard MinIO client configuration, including an `aliases` dictionary.

For example:

```json
{
  "version": "10",
  "aliases": {
    "jasmin": {
      "url": "https://objectstore.example.org",
      "accessKey": "ACCESS_KEY",
      "secretKey": "SECRET_KEY",
      "api": "s3v4",
      "path": "auto"
    },
    "project_a": {
      "url": "https://project-a.example.org",
      "accessKey": "ACCESS_KEY",
      "secretKey": "SECRET_KEY",
      "api": "s3v4",
      "path": "auto"
    }
  }
}
```

The implementation must not assume that every optional field is present.

The configuration reader should:

- Read the default MinIO configuration location.
- Optionally support an alternative configuration file through an environment variable or command-line option.
- Validate the requested alias.
- Extract the endpoint URL and credentials.
- Provide useful errors for missing or malformed configuration.
- Never print credentials.

Do not modify the MinIO configuration file.

### 3.2 Configuration compatibility

The initial implementation should support the existing MinIO alias format.

Additional configuration formats are outside the scope of the initial implementation.

In particular, do not introduce AWS credentials files or require users to maintain duplicate credentials.

## 4. Command-line interface

The executable should be called `s3j`.

The intended interface is:

    s3j <s5cmd arguments>

The key difference from native s5cmd is that remote paths can use MinIO-style aliases.

For example:

```bash
s3j ls jasmin/
s3j ls jasmin/mybucket/
s3j ls jasmin/mybucket/data/
s3j cp local.nc jasmin/mybucket/
s3j cp jasmin/mybucket/data.nc .
s3j sync ./data jasmin/mybucket/data/
s3j rm jasmin/mybucket/old.nc
```

The frontend translates these into native s5cmd commands.

For example:

```bash
s3j ls jasmin/mybucket/
```

becomes conceptually:

```bash
s5cmd \
    --endpoint-url https://objectstore.example.org \
    ls s3://mybucket/
```

The endpoint credentials are supplied through environment variables:

- `AWS_ACCESS_KEY_ID`
- `AWS_SECRET_ACCESS_KEY`

These should be set in the subprocess environment, not exposed as command-line arguments.

Preserve the user's existing environment, overriding only the relevant credential variables for the subprocess.

### 4.1 Alias syntax

The syntax is:

    alias/bucket/key

Interpretation:

- `alias/` identifies the MinIO endpoint.
- `alias/bucket/` identifies a bucket.
- `alias/bucket/key` identifies an object or prefix.

The frontend converts these paths into standard S3 URLs:

    s3://bucket/key

The alias itself is not passed to s5cmd.

### 4.2 Endpoint selection

An invocation must resolve to exactly one endpoint.

For example:

```bash
s3j cp local.nc jasmin/data/file.nc
```

is valid.

However:

```bash
s3j cp jasmin/data/file.nc project_a/data/file.nc
```

should be rejected initially.

s5cmd uses one endpoint configuration per invocation. Supporting operations across multiple independent endpoints would require more complicated orchestration and is outside the initial scope.

If no endpoint can be identified, provide a helpful error explaining the required alias syntax.

### 4.3 Native s5cmd arguments

The frontend should preserve native s5cmd functionality.

It should not attempt to reproduce the `mc` command language.

Examples:

```bash
s3j cp --help
s3j ls --help
s3j rm --help
```

The frontend should pass through native s5cmd options and commands.

Global s5cmd options should remain supported.

The implementation must distinguish command options from remote path arguments and must not blindly rewrite arbitrary strings containing `/`.

Initially, support the commonly used commands:

- `ls`
- `cp`
- `mv`
- `rm`
- `sync`
- `du`
- `rb`
- `mb`
- `cat`
- `select`

Other commands should be passed through where their argument structure is understood, or rejected with a clear explanation rather than silently misinterpreted.

Investigate the argument conventions of each supported command before implementing path rewriting.

## 5. s5cmd execution

Use Python's `subprocess` module.

Requirements:

- Invoke s5cmd directly, without using a shell.
- Preserve stdout and stderr.
- Preserve the s5cmd exit status.
- Support interruption with Ctrl-C.
- Do not capture or buffer large transfer output unnecessarily.
- Do not expose credentials.
- Provide a useful error if s5cmd is not installed or cannot be found.

The wrapper should support both interactive use and scripting.

For normal commands, output should be passed directly through to the terminal.

Do not introduce Python-side parsing of s5cmd listing output unless absolutely necessary.

### 5.1 Executable discovery

Initially assume `s5cmd` is available on PATH.

Provide a clear diagnostic if it is missing.

Do not automatically download or install the executable.

## 6. Tab completion

Dynamic shell completion is an important feature.

The objective is to retain the convenience of MinIO's interactive completion behaviour.

Completion should ideally support:

1. MinIO endpoint aliases.
2. Bucket names following an alias.
3. Object keys and prefixes following an alias and bucket.

Examples:

Typing:

    s3j ls ja<TAB>

should offer:

    jasmin/

Typing:

    s3j ls jasmin/<TAB>

should offer available buckets.

Typing:

    s3j ls jasmin/mybucket/da<TAB>

should offer matching object keys or prefixes.

### 6.1 Implementation

Investigate Typer or argcomplete for shell completion.

Dynamic completion will require querying the relevant endpoint.

Use the S3 API through boto3 for this purpose initially.

Use `list_buckets` for bucket completion and `list_objects_v2` with an appropriate prefix and delimiter for object completion.

Completion must:

- Be read-only.
- Respect the credentials associated with the selected alias.
- Handle network errors gracefully.
- Avoid excessive API requests.
- Avoid blocking the shell unnecessarily.
- Never display credentials.

Do not use s5cmd output as a machine-readable completion interface.

Completion should be implemented as a separate component so that it can be improved independently.

## 7. Python package structure

Keep the initial implementation deliberately small.

Suggested structure:

```text
s5jasmintools/
    __init__.py
    cli.py
    config.py
    paths.py
    runner.py
    completion.py
```

Responsibilities:

| Module | Responsibility |
|---|---|
| `cli.py` | Command-line entry point and argument handling |
| `config.py` | Reading and validating MinIO configuration |
| `paths.py` | Resolving aliases and translating paths |
| `runner.py` | Constructing and executing s5cmd commands |
| `completion.py` | Shell completion |

Use `pyproject.toml` to define the package and executable.

The installed command should be:

    s3j

The package should not require users to install the MinIO Python SDK.

boto3 is acceptable for dynamic completion, but should not be required for normal s5cmd operations.

## 8. Error handling

Provide useful diagnostics for:

- Missing MinIO configuration.
- Invalid JSON configuration.
- Unknown endpoint alias.
- Missing endpoint URL.
- Missing credentials.
- Missing s5cmd executable.
- Unsupported command syntax.
- Multiple endpoint aliases in one invocation.
- Network or authentication failures.

Where possible, preserve the original s5cmd error messages.

Do not obscure useful S3 error information.

## 9. Security

Credentials are read from the existing MinIO configuration.

Requirements:

- Never print credentials.
- Never include credentials in subprocess arguments.
- Never write credentials to temporary files.
- Never modify the MinIO configuration.
- Do not log credential-bearing environment variables.
- Preserve normal file permissions and recommend restrictive permissions on the configuration file.

## 10. Testing

Implement unit tests for:

### Configuration

- Reading a valid MinIO configuration.
- Reading multiple aliases.
- Unknown aliases.
- Missing credentials.
- Missing endpoint URLs.
- Malformed configuration.
- Alternative configuration file location.

### Path translation

- Alias only.
- Alias and bucket.
- Alias, bucket and object.
- Local paths.
- Paths containing spaces.
- Paths containing wildcard characters.
- Paths with trailing slashes.
- Paths containing unusual but valid object-key characters.
- Multiple remote paths.
- Multiple endpoint aliases.

### Command execution

- Correct endpoint selection.
- Correct credential environment.
- Correct argument ordering.
- Preservation of stdout and stderr.
- Preservation of exit status.
- Missing executable.
- Ctrl-C handling.

### Completion

- Alias completion.
- Bucket completion.
- Prefix completion.
- Network failure.
- Unknown alias.

Use mocked subprocess and S3 clients in unit tests. Do not require access to a live object store.

## 11. Performance

Performance is an important consideration.

The primary reason for selecting s5cmd is its efficient implementation of S3 operations.

The wrapper must introduce negligible overhead.

In particular:

- Do not perform Python-side object listings for normal `ls` commands.
- Do not enumerate remote objects before transfers.
- Do not parse transfer output.
- Do not implement a Python transfer engine.
- Do not introduce unnecessary subprocesses.

Benchmark the wrapper against direct s5cmd execution to verify that its overhead is negligible.

## 12. Out of scope

The initial implementation should not:

- Reimplement MinIO `mc`.
- Implement a general-purpose Python S3 client.
- Implement bucket creation or deletion management.
- Implement bucket policy management.
- Implement anonymous publication or embargo management.
- Implement cross-endpoint transfers.
- Introduce a new credentials/configuration format.
- Automatically install or update s5cmd.

These higher-level management functions may eventually belong in a separate `cephstore` Python utility.

The frontend should remain independent of that utility.

## 13. Suggested implementation sequence

Implement in the following order:

1. Configuration reader.
2. Alias and path resolution.
3. Basic s5cmd subprocess execution.
4. Support for `ls`, `cp`, `mv`, `rm` and `sync`.
5. Remaining supported commands.
6. Unit tests.
7. Shell completion.
8. Performance testing.

Keep the implementation small and avoid unnecessary abstractions.

## 14. Acceptance criteria

The implementation is considered complete when:

1. An existing `~/.mc/config.json` works without modification.
2. Users can select endpoints using their existing MinIO aliases.
3. Users can use familiar `alias/bucket/key` paths.
4. Standard s5cmd commands and options work through the wrapper.
5. Credentials are never exposed in command-line arguments or output.
6. Shell completion works for aliases, buckets and object prefixes.
7. Normal object listing and transfer operations are executed by s5cmd.
8. The wrapper introduces negligible performance overhead.
9. The package installs cleanly using pip.
10. Unit tests cover configuration, path translation, execution and completion.
11. Complete sphinx documentation is available and consistent with the command line.

The guiding principle is simple:

**Make s5cmd feel like a natural replacement for the object-operation part of `mc`, while retaining the existing MinIO configuration and endpoint naming conventions.**
