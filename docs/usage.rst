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
The remaining arguments are passed to ``s5cmd`` unchanged.

Each invocation must use exactly one endpoint alias.
Command help is passed through to s5cmd:

.. code-block:: console

   s3j cp --help
   s3j ls --help
