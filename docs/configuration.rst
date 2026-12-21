Configuration
=============

``s3j`` reads ``~/.mc/config.json`` without modifying it.

.. code-block:: json

   {
     "aliases": {
       "jasmin": {
         "url": "https://objectstore.example.org",
         "accessKey": "ACCESS_KEY",
         "secretKey": "SECRET_KEY"
       }
     }
   }

Use ``--config FILE`` or set ``S3J_CONFIG`` to select another file.

Object operations pass credentials to s5cmd through
``AWS_ACCESS_KEY_ID`` and ``AWS_SECRET_ACCESS_KEY`` environment variables.
They are never placed in subprocess arguments.

Bucket and policy operations use the selected alias's endpoint URL and
credentials through boto3.
Boto3 is a required package dependency.
Credentials are not printed or passed as command-line arguments.
