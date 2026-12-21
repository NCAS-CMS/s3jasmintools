Bucket and access control
=========================

Access-management commands use the same endpoint aliases and credentials as
ordinary object operations.
Every command targets one explicit ``endpoint/bucket`` pair.
Object keys and prefixes are not accepted as access-management targets.

Capability model
----------------

The client does not detect or assign account roles.
Users may have full account permissions, bucket creation and policy
permissions, or access to only one bucket.
The same command can therefore succeed for one credential and be denied for
another.
The S3 service remains authoritative, and its error is reported with an
actionable explanation where possible.

For a single-bucket credential, the target should be the bucket that the
service allows it to manage.
The client-side target format is a usability safeguard, not a security
boundary.
The service must enforce the actual restriction.

Bucket creation
---------------

Create a bucket with the selected endpoint alias:

.. code-block:: console

   s3j bucket create jasmin/mybucket

Bucket creation is sent directly to the selected S3 endpoint.
The command reports an authorization failure or an already-existing bucket
without treating it as success.

Named-user access
-----------------

The command forms reserved for named-user access are:

.. code-block:: console

   s3j access grant jasmin/mybucket USER
   s3j access revoke jasmin/mybucket USER

These commands currently fail with an explicit not-implemented diagnostic.
The supported mapping from a JASMIN username to an S3 bucket-policy
``Principal`` has not been confirmed.
The client does not guess the identity syntax or claim that a grant or revoke
succeeded.

Anonymous read
--------------

Grant or revoke anonymous read access:

.. code-block:: console

   s3j access anon-read grant jasmin/mybucket
   s3j access anon-read revoke jasmin/mybucket

A grant contains exactly two permissions:

* ``s3:ListBucket`` on ``arn:aws:s3:::mybucket``.
* ``s3:GetObject`` on ``arn:aws:s3:::mybucket/*``.

Anonymous upload, modification, and deletion are not provided.
Raw policy input is also rejected if an anonymous Allow statement includes
actions beyond ``s3:ListBucket`` and ``s3:GetObject``.
An Allow statement using ``NotPrincipal`` cannot be used to add other actions.

The command reads the current bucket policy, then changes only the two
statements it owns.
It preserves unrelated statements and refuses to overwrite a different
statement that reuses one of its stable statement identifiers.
Repeated grants and revocations are harmless.
If the current policy cannot be read, the command fails instead of replacing
it blindly.

Policy inspection and raw replacement
-------------------------------------

Inspect the current policy or explicitly replace it from a JSON file:

.. code-block:: console

   s3j policy get jasmin/mybucket
   s3j policy set jasmin/mybucket policy.json

``policy get`` prints the policy as formatted JSON.
If no policy is configured, it reports that state separately from access
denied, a missing bucket, or a service/network failure.

``policy set`` replaces the complete policy document.
Use it only when replacing the whole policy is intended.
The input must be valid JSON with a supported policy ``Version`` and valid
``Statement`` entries.
The service may reject policy actions or principals that its implementation
does not support.

Dry-run and confirmation
------------------------

Policy-changing commands require confirmation by default.
They show the intended operation before asking for confirmation.

Use ``--dry-run`` to show the proposed policy without applying it.
Anonymous-read dry runs first read the existing policy so the displayed
proposal includes unrelated statements that will be preserved.
Use ``--yes`` or ``-y`` to skip interactive confirmation in scripts.

.. code-block:: console

   s3j access anon-read grant jasmin/mybucket --dry-run
   s3j access anon-read revoke jasmin/mybucket --yes
   s3j policy set jasmin/mybucket policy.json --dry-run
   s3j policy set jasmin/mybucket policy.json --yes

The raw ``policy set --dry-run`` command validates and displays the input
without sending it to the service.
Bucket creation is not a policy change and does not prompt for confirmation.

Errors and service support
--------------------------

Access denied, missing buckets, existing buckets, invalid policy/principal
responses, and endpoint/network failures are reported distinctly.
Authorization failures explain that bucket or policy administration
permission may be missing without claiming to know the credential's formal
role.

Support for bucket-policy APIs, named-user principal syntax, and the deployed
Ceph/JASMIN policy model must be confirmed against the service.
The client does not infer a capability before making a request.
