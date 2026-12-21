Usage
=====

Remote paths use MinIO-style alias notation.

.. code-block:: console

   s3j ls jasmin/
   s3j ls jasmin/mybucket/
   s3j cp local.nc jasmin/mybucket/data.nc
   s3j cp jasmin/mybucket/data.nc .
   s3j sync ./data jasmin/mybucket/data/
   s3j rm jasmin/mybucket/old.nc

The wrapper converts remote aliases to ``s3://bucket/key`` paths.
Except for wrapper-owned commands and the listing conveniences described below,
arguments are passed to ``s5cmd`` unchanged.
Listing an endpoint alone, such as ``s3j ls jasmin/``, lists its buckets.
Bucket listings use ``BKT  name/`` in the same column as directory entries.
The native s5cmd output is retained with ``--json`` or ``--show-fullpath``.

Each invocation must use exactly one endpoint alias.
Command help is passed through to s5cmd:

.. code-block:: console

   s3j cp --help
   s3j ls --help

Listing folders and disk usage
------------------------------

``ls`` accepts a folder prefix with or without a trailing slash.
``du`` accepts a bucket or folder without requiring a wildcard:

.. code-block:: console

   s3j ls jasmin/mybucket/folder
   s3j du --humanize jasmin/mybucket
   s3j du jasmin/mybucket/folder

Use ``-r`` or ``--recursive`` after ``ls`` to list objects at every depth
within a bucket or folder:

.. code-block:: console

   s3j ls -r jasmin/mybucket
   s3j ls --recursive jasmin/mybucket/folder

Recursive listing requires a bucket or folder; it cannot start at an
endpoint alias alone.
It uses s5cmd's wildcard listing and does not download object contents.
The global ``-r`` option before ``ls`` remains s5cmd's retry-count option.

Folder detection checks whether the slash-terminated prefix contains an
object, ignoring a marker object whose name is the prefix itself.
When it does, the folder contents take precedence over an object with the
same name.
Without contents, the target remains an object, including a zero-byte object.
An explicitly slash-terminated ``ls`` retains native s5cmd behavior.

Detecting a folder requires an additional, bounded S3 listing request and
therefore permission to list that prefix.
Failures are reported rather than silently treating the target as an object.
``du`` then lists the objects to calculate their combined size and count;
it does not download their contents.
Explicit wildcard paths and version-specific object requests retain their
native s5cmd behavior.
Dry runs do not check for folders; use a trailing slash with ``ls`` or an
explicit wildcard with ``du`` to preview a folder operation.

Viewing remote files
--------------------

Use ``s3j more alias/bucket/key`` to read a single remote object.

.. code-block:: console

   s3j more jasmin/mybucket/notes.txt
   s3j more jasmin/mybucket/config.json
   s3j more jasmin/mybucket/data.nc
   s3j more --help

UTF-8 text streams to the system ``more`` pager on a terminal.
Redirected or piped output is written directly, without an interactive pager.
JSON files are pretty-printed with two-space indentation.
Valid JSON objects and arrays are also recognised without a JSON extension.
Malformed ``.json`` files report an error; other non-JSON text is unchanged.
JSON must fit in memory to be formatted.

HDF5 and NetCDF4 files display the metadata produced by ``p5dump``.
The Python function behind ``p5dump`` reads a seekable fsspec file using the
selected alias's endpoint and credentials.
The complete remote data file is not downloaded first.
Formatted JSON and metadata output use temporary files that are removed on exit.
Classic NetCDF3 and other binary formats are not supported.
Remote paths with spaces should be quoted.

Bucket and access management
----------------------------

Bucket administration and bucket policies use the same MinIO endpoint aliases
and credentials as object commands.
The endpoint and bucket are explicit in every target.

.. code-block:: console

   s3j bucket create jasmin/mybucket
   s3j access anon-read grant jasmin/mybucket
   s3j policy get jasmin/mybucket

See :doc:`access_control` for all commands, policy safeguards, and current
limitations.

Shell completion
----------------

The Conda environment includes the completion dependencies.
For a pip installation, install the optional ``completion`` extra:

.. code-block:: console

   pip install -e '.[completion]'

Enable completion in Bash:

.. code-block:: bash

   eval "$(register-python-argcomplete s3j)"

In Zsh, run ``autoload -U compinit && compinit`` first, then use:

.. code-block:: zsh

   eval "$(register-python-argcomplete --shell zsh s3j)"

Add the appropriate commands to the shell startup file to enable completion in
future sessions.
Completion suggests local files and aliases as well as buckets and object
prefixes.
Bucket and object suggestions use read-only S3 list requests with the selected
alias's credentials.
At most one page of results is requested per completion.
Type a longer object prefix if the desired object is not in the first page.
Requests use short connection and read timeouts without retries.
