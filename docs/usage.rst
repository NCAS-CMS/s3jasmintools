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

On a terminal, s3j-managed text highlights endpoint aliases in cyan and bucket
names in magenta where they appear.
Other text remains in the terminal's default colour.
Set ``NO_COLOR`` to a nonempty value to disable colours.
Redirected output, JSON, and native s5cmd output remain uncoloured by s3j.

Each invocation must use exactly one endpoint alias.
Command help is passed through to s5cmd, except for wrapper-owned commands
and ``du``:

.. code-block:: console

   s3j cp --help
   s3j ls --help

Listing folders and disk usage
------------------------------

``ls`` accepts a folder prefix with or without a trailing slash.
``du`` accepts a bucket or folder without requiring a wildcard:

.. code-block:: console

   s3j ls jasmin/mybucket/folder
   s3j ls --raw-bytes jasmin/mybucket/folder
   s3j du jasmin/mybucket
   s3j du --raw-bytes jasmin/mybucket
   s3j du jasmin/mybucket/folder

``ls`` and ``du`` display human-readable sizes by default.
Use ``--raw-bytes`` with either command for exact sizes in bytes.
``ls --humanize`` and ``ls -H`` remain available for compatibility.
``du`` text output identifies the original alias target, including any wildcard.
JSON output retains the native s5cmd format.
The former ``du --humanize`` and ``du -H`` options are no longer accepted.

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
native s5cmd selection behavior.
Dry runs do not check for folders; use a trailing slash with ``ls`` or an
explicit wildcard with ``du`` to preview a folder operation.

Creating an empty folder
------------------------

Use ``mkdir`` to create a zero-byte folder marker in an existing bucket:

.. code-block:: console

   s3j mkdir jasmin/mybucket/a/b

The trailing slash is optional.
Intermediate folder prefixes are implicit; no separate parent markers are
created.
The command fails if the folder marker or any object below the folder already
exists, or if an object has the same name as the folder.
Use ``s3j bucket create`` rather than ``mkdir`` to create a bucket.

The command checks the target before writing, using list and object-read
permissions, and requires permission to write the marker.
These checks depend on the service's listing consistency and are not atomic.
Another writer could create or change the same marker between the check and
the write, in which case the write could overwrite it.

Removing buckets and folders
----------------------------

``rmdir`` removes an empty bucket or an empty folder:

.. code-block:: console

   s3j rmdir jasmin/mybucket
   s3j rmdir jasmin/mybucket/folder

Without ``--force``, a nonempty target is rejected.
An empty folder must have a zero-byte object named with a trailing slash;
S3 does not otherwise represent an empty folder.
Such a marker is indistinguishable from an ordinary zero-byte object with the
same name.
An absent prefix or a nonempty object is not treated as an empty folder.

To delete a nonempty target, use ``--force``:

.. code-block:: console

   s3j --force rmdir jasmin/mybucket
   s3j --force rmdir jasmin/mybucket/folder

The command reports the number of objects and their total size in bytes,
including any folder marker, and asks for confirmation before deleting.
``--force`` is also accepted after ``rmdir``.
An empty answer, a negative answer, or end of input cancels the operation.
There is no option to bypass the confirmation.
Deletion is permanent for unversioned objects.

The command refuses buckets with versioning enabled or suspended, and fails
if it cannot determine their versioning status.
It requires permission to inspect versioning and list the target, as well as
the appropriate object-read and delete permissions.
Removing a bucket also requires bucket-deletion permission.

Forced removal lists the entire target to calculate its size, stores the
preview in memory, and checks it again after confirmation.
It also checks each object's metadata immediately before deletion.
Large targets can therefore take time and use substantial memory.
Only previewed object keys are deleted, and remaining contents are reported.
The operation is not transactional: a failure can leave partial deletions.
Other writers may change contents between the final check and deletion, and
the checks depend on the service's listing consistency and metadata.
Object listings may include fractional seconds that the HEAD response omits.
In that case, the final metadata check compares timestamps to whole seconds.
A same-second change with the same size and ETag may therefore go undetected.
Stop other writers first if that risk is unacceptable.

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
