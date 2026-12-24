# s3jtools

`s3j` is a lightweight MinIO-compatible frontend for `s5cmd`.

It reads endpoint aliases and credentials from `~/.mc/config.json`, translates
remote paths from `alias/bucket/key` notation to `s3://bucket/key`, and executes
`s5cmd` without exposing credentials on the command line.


## Installation

If upgrading from `s3jasmintools`, uninstall it first.
Both distributions provide the `s3j` command.

```bash
pip uninstall s3jasmintools
```

```bash
pip install -e .
```

The Python import is `s3jtools`; the old import name is not provided.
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

On terminals, s3j-managed text shows aliases in cyan and buckets in magenta.
Set `NO_COLOR` to a nonempty value to disable colours.
Redirected output, JSON and native s5cmd output remain uncoloured by s3j.

Use `s3j --help` for wrapper help.
Help for s5cmd commands other than `du` is passed to s5cmd, for example
`s3j cp --help`.

List folder contents or total the objects in a bucket or folder without adding
a trailing slash or wildcard:

```bash
s3j ls jasmin/mybucket/folder
s3j ls --raw-bytes jasmin/mybucket/folder
s3j ls -r jasmin/mybucket/folder
s3j du jasmin/mybucket
s3j du --raw-bytes jasmin/mybucket
s3j du jasmin/mybucket/folder
```

Folder detection makes a bounded S3 list request and requires list permission.
If a prefix has contents, it takes precedence over an object of the same name.
Without contents, an object remains an object, even when it is empty.
Both `ls` and `du` display human-readable sizes by default.
Use `--raw-bytes` with either command for exact sizes in bytes.
The `du` calculation lists objects but does not download them.
Text output shows the original alias target; JSON retains s5cmd's format.
The former `du --humanize` and `du -H` options are no longer accepted.
Use `ls -r` or `ls --recursive` to list all objects beneath a bucket or
folder; recursive listings cannot start at an endpoint alias alone.

Create an empty folder marker with `s3j mkdir jasmin/mybucket/folder`.
It fails if the folder or an object at that name already exists.
The existence check and write are not atomic, so concurrent writes can race.

Remove an empty bucket or empty folder marker with `s3j rmdir`:

```bash
s3j rmdir jasmin/mybucket/folder
s3j --force rmdir jasmin/mybucket
```

Forced removal reports the object count and size and requires confirmation.
It refuses versioned buckets, and it can partially complete if an error occurs.
Checks before deletion reduce but cannot eliminate concurrent-write risks.
See the usage documentation for folder-marker and permission details.

View remote files with the wrapper-owned `more` command:

```bash
s3j more jasmin/mybucket/notes.txt
s3j more jasmin/mybucket/config.json
s3j more jasmin/mybucket/data.nc
```

Text streams to system `more`, JSON is pretty-printed, and HDF5/NetCDF4
metadata is displayed using the Python function behind `p5dump`.
Remote reads use fsspec/s3fs and the selected alias's credentials.
Piped output bypasses the interactive pager.
Classic NetCDF3 and other binary formats are unsupported.
Use `s3j more --help` for command help.

Bucket administration and bucket-policy commands use the same explicit
endpoint aliases and credentials:

```bash
s3j bucket create jasmin/mybucket
s3j access anon-read grant jasmin/mybucket
s3j access anon-read revoke jasmin/mybucket
s3j policy get jasmin/mybucket
s3j policy set jasmin/mybucket policy.json --dry-run
s3j policy set jasmin/mybucket policy.json --yes
```

Policy changes require confirmation unless `--yes` is supplied.
Use `--dry-run` to display the proposed policy without applying it.
Anonymous-read access is limited to bucket listing and object reading.
Named-user grant/revoke operations remain unavailable until JASMIN's S3
principal mapping is confirmed.
`policy set` replaces the complete policy; anonymous write grants are rejected.

## Shell completion

The Conda environment includes the completion dependencies.
For pip installations, install the optional extra:

```bash
pip install -e '.[completion]'
```

Enable completion in Bash:

```bash
eval "$(register-python-argcomplete s3j)"
```

For Zsh, run `autoload -U compinit && compinit` first, then use:

```bash
eval "$(register-python-argcomplete --shell zsh s3j)"
```

Add the appropriate commands to the shell startup file to enable completion in
future sessions.
Completion suggests aliases, local files, buckets, and object prefixes.
Remote suggestions require read-only S3 list permissions.
Each request uses the selected alias and returns at most one page of results.
Type a longer object prefix if the desired object is not in the first page.
Connection and read timeouts are short, and failed requests are not retried.

## Documentation

The Sphinx documentation uses Markdown with MyST.
Install the documentation dependencies and build the HTML with:

```bash
pip install -e '.[docs]'
sphinx-build -a -b html docs docs/_build/html
```

Open `docs/_build/html/index.html` to view the result.
