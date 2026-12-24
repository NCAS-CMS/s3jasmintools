# Object Store Fundamentals

Some important things to get your head around if your only experience of storage is normal (POSIX) disk:

There are several key distinctions in practice between standard POSIX disk, and object store:

1. Object stores manage data as discrete immutable objects, each with its own identifier (key). 
    - Objects must be uploaded as complete entities, you can't change it after writing it (and so no updates). You can't _write_ a NetCDF file to an object store, though you can _copy_ a NetCDF file to an object store.
    - Objects need to be read with the full URL, though nearly all object stores include the concept of a "range-get", that is, one can _read_ part of an object using a particular URL syntax.
2. Object stores really only have two levels of storage: buckets and objects. Objects sit inside buckets. 
    - As a consequence, folders/directories don't really exist, and our software has to mimic their behaviour. `s3j` tries to do some of that mimicry.
3. Access control is done using policy documents. `s3j` tries to hide this complexity.
