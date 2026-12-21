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
Except for wrapper-owned commands, arguments are passed to ``s5cmd`` unchanged.
Listing an endpoint alone, such as ``s3j ls jasmin/``, lists its buckets.
Bucket listings use ``BKT  name/`` in the same column as directory entries.
The native s5cmd output is retained with ``--json`` or ``--show-fullpath``.

Each invocation must use exactly one endpoint alias.
Command help is passed through to s5cmd:

.. code-block:: console

   s3j cp --help
   s3j ls --help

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
