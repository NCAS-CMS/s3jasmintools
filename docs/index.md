# s3jtools

`s3j` provides a lightweight set of command line functions for working with
remote [object stores](fundamentals.md).
It is intended to provide some "home comforts" for users familiar with
traditional file systems and command line operations.
The distribution and Python import are named `s3jtools`; the command is `s3j`.


There are many packages with similar functionality, but the objectives here are
to:

1.  marry the simplicity of the MinIO command line API with the power,
    performance, and open source nature of `s5cmd`.
2.  add a simple method for manipulating permissions of remote resources, in
    particular to grant/revoke anonymous read access, and
3.  add a simple "more"-like command for inspecting remote objects (text, json,
    netcdf4/ HDF5).

```{toctree}
:maxdepth: 2
:caption: Contents:

usage
access_control
configuration
fundamentals
```
