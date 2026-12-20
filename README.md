# s3jasmintools

`s3j` is a lightweight MinIO-compatible frontend for `s5cmd`.

It reads endpoint aliases and credentials from `~/.mc/config.json`, translates
remote paths from `alias/bucket/key` notation to `s3://bucket/key`, and executes
`s5cmd` without exposing credentials on the command line.

## Installation

```bash
pip install -e .
```

The Conda environment defined in `environment.yaml` includes `s5cmd`.
If installing without that environment, install `s5cmd` separately and ensure
it is available on `PATH`.

## Usage

```bash
s3j ls jasmin/
s3j ls jasmin/mybucket/
s3j cp local.nc jasmin/mybucket/data.nc
s3j cp jasmin/mybucket/data.nc .
s3j sync ./data jasmin/mybucket/data/
s3j rm jasmin/mybucket/old.nc
```

Each invocation must use exactly one alias.
Use `--config FILE` or `S3J_CONFIG` to select a different MinIO configuration.

Use `s3j --help` for wrapper help.
Command-specific help is passed directly to s5cmd, for example
`s3j cp --help`.
