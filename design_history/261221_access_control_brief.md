# Agent hand-off: permission management for `s3jasmintools`

## Purpose

Extend `s3jasmintools` with a small, usable interface for managing bucket access on 
the JASMIN Ceph S3-compatible object store.

The full JASMIN access-management tooling is not yet available to users. 
In the meantime, design around the three capability levels below. 
Do not assume that the eventual Ceph/JASMIN administration interface or permission model is already known.


## 1. User capability levels

The interface must work for users with one of three capability sets:

1. **Full power**
   - Can carry out all operations permitted by the underlying account, including creating buckets.
   - Can manage access policies.

2. **Bucket creation and policy management**
   - Can create buckets.
   - Can apply and manage access policies on buckets they are allowed to administer.

3. **Single-bucket user**
   - Can interact with one designated bucket.
   - Can set and manage access policies within that bucket.
   - Must not need broader account or bucket-administration privileges.

These are capability paths, not necessarily three literal roles that the client should try to identify. 
Do not hard-code assumptions about role names or attempt unreliable role detection.

Expose operations naturally and handle authorization failures from the service with clear diagnostics. 
Where practical, explain which capability appears to be missing without pretending to know the user's formal role.

## 2. Access-policy operations required

The access-management interface should support:

- Granting a named user access to a bucket.
- Revoking a named user's access to a bucket.
- Granting anonymous/public read access.
- Revoking anonymous/public read access.

**Anonymous write access must never be offered.** 
Do not provide a way to grant anonymous object upload, modification, or deletion.

For anonymous read, the intended S3 permissions are:

- `s3:ListBucket` on the bucket ARN, to allow listing.
- `s3:GetObject` on the bucket's object ARN (`bucket/*`), to allow reading objects.

Do not include anonymous `PutObject`, `DeleteObject`, or other write permissions. 
Keep bucket listing and object reading explicit rather than treating “public” as unrestricted access.

Named-user access should grant only the operations actually required. 
The exact mapping from a JASMIN/Ceph user identity to S3 policy `Principal` syntax must be confirmed against the deployed service and its supported policy model outside of this exercise. If we can't implement something because we don't know the relevant details, put a stub with 
NotImplementedError('JASMIN context not yet understood') (or equivalent).

## 3. Proposed command-line shape

Keep one user-facing executable (proposed name: `s3j`) with clear command namespaces:

- `bucket` — bucket-level operations, including creation where authorized.
- `access` — common, high-level access grants and revocations.
- `policy` — lower-level policy inspection or management for advanced users and diagnostics.

Ordinary users should not have to construct JSON policy documents for common tasks. 
The `access` commands should provide safe, narrow operations; `policy` is the escape hatch for cases that genuinely require raw policy handling.

Illustrative command shape (names and exact syntax are proposals to refine against the existing CLI):

```bash
s3j bucket create <endpoint>/<bucket>

s3j access grant <endpoint>/<bucket> <user>
s3j access revoke <endpoint>/<bucket> <user>

s3j anon-read grant <endpoint>/<bucket>
s3j anon-read revoke-anonymous-read <endpoint>/<bucket>

s3j policy get <endpoint>/<bucket>
s3j policy set <endpoint>/<bucket> <policy-file>
```

Use the project's established endpoint/alias and bucket notation if it already exists; 
do not introduce a second configuration or credential mechanism just for access management.

The endpoint/tenancy must remain explicit. 
Users may have multiple independent object-store endpoints/tenancies, so commands must not accidentally apply a policy to the wrong endpoint.


## 4. Policy-editing behaviour

Policy updates should be safe and minimally destructive.

- Make policy changes idempotent: repeating a grant should not create duplicate statements; repeating a revoke should be harmless.
- Preserve unrelated policy statements and permissions.
- Add, update, or remove only the statement(s) owned by the relevant high-level operation.
- Do not replace an entire bucket policy merely to add or remove one grant unless the caller explicitly uses the raw `policy` interface.
- Match statements carefully. Use stable statement identifiers (`Sid`) where possible; do not delete unrelated statements just because their actions or principals look similar.
- Validate generated policy JSON before sending it.
- Clearly distinguish “no policy exists” from “policy could not be read because access was denied or the service failed”.
- Do not claim a policy change succeeded until the S3 API confirms it.

If the backend cannot reliably read/merge policies or does not support the required operation, fail clearly rather than falling back to destructive replacement.

## 5. Safety and user experience

For policy-changing commands:

- Show the intended change in understandable terms.
- Provide a `--dry-run` mode that displays the proposed policy change without applying it.
- Require confirmation for consequential changes by default, with a conventional `--yes`/`-y` option for scripting.
- Make grant/revoke operations report what changed, or that the requested state was already in place.
- Never offer anonymous write access, including through shortcuts, defaults, or generated raw-policy templates.
- Avoid printing secrets or credentials.
- Preserve useful underlying S3/Ceph error information, while translating common authorization failures into actionable messages.

Do not infer that a user has a particular capability before attempting an operation. The object store remains authoritative.

## 6. Scope and prefixes

Treat endpoint/tenancy and bucket as first-class parts of the target. 
If prefixes are supported, make the scope explicit: bucket-wide access and prefix/object-level access are not interchangeable.

The initial requirement is bucket-level access. Do not silently turn a bucket-level grant into an object-prefix grant, or vice versa. Prefix-level policy support can be added deliberately once its semantics and user requirements are clear.

## 7. Relationship to object operations

Keep access management separate from the fast path for ordinary object operations.

The existing direction for `s3jasmintools` is to use `s5cmd` for efficient object listing and transfers, with a thin Python-facing command layer. Policy and bucket administration are control-plane operations and may use a suitable S3 API client (for example, boto3) rather than trying to force them through `s5cmd`.

Do not implement a Python transfer engine or slow down normal `ls`, `cp`, or `sync` operations to support access management.

Keep access-management code modular so it can accommodate changes when JASMIN exposes its full access tooling.

## 8. Error handling and capability differences

Expect the same command to work for one user and fail for another because their server-side capabilities differ.

Handle at least:

- Access denied / insufficient permission.
- Bucket does not exist.
- Bucket already exists.
- No bucket policy currently configured.
- Invalid or unsupported principal.
- Unsupported policy action or policy format.
- Endpoint/network failure.
- Policy read succeeds but policy update fails (and vice versa).

Do not translate every failure into “you do not have permission”; preserve the distinction between authorization, missing resources, invalid requests, and service/network errors.

For a single-bucket user, ensure operations are constrained to the bucket they are actually allowed to manage. The service must enforce this too; client-side checks are usability safeguards, not a security boundary.

## 9. Testing expectations

Use unit tests with mocked S3/API calls; tests should not require a live JASMIN object store.

Cover:

- Each of the three capability paths, including expected success and access-denied cases.
- Bucket creation for users who can and cannot create buckets.
- Named-user grant and revoke.
- Anonymous read grant and revoke.
- Explicit absence of anonymous write permissions in all generated policies.
- Idempotency of repeated grants and revocations.
- Preservation of unrelated policy statements.
- Empty/no-existing-policy behaviour.
- Invalid policy JSON and invalid principals.
- Endpoint and bucket selection, including multiple configured endpoints.
- Dry-run and confirmation behaviour.
- Service errors and authorization failures.

Include policy-level assertions that anonymous permissions contain only the intended read/list actions and the correct bucket/object resources.

## 10. Decisions versus items to confirm

### Decisions captured

- Support the three capability paths described in section 1.
- Support named-user grants and revocations.
- Support anonymous read grants and revocations.
- Never allow anonymous write.
- Prefer high-level access commands over requiring ordinary users to author JSON.
- Preserve unrelated policy statements when editing policies.
- Use confirmation and dry-run safeguards.
- Do not rely on client-side role detection; let the service authorize operations.

### Confirm before finalising implementation

1. What exact identity string should be used for a “named user” in a Ceph S3 bucket policy? Confirm the supported `Principal` representation and whether the service maps JASMIN usernames to S3 principals.
2. Does the deployed Ceph RGW support the relevant bucket-policy APIs and the exact actions/principal forms required?
3. Can users read the current bucket policy before updating it, and are policy read and write permissions granted together?
4. How is the single-bucket restriction represented and enforced by the service? Is it guaranteed server-side?
5. Are bucket creation and policy administration available through the same S3 endpoint and credentials as ordinary object access?
6. What is the existing `s3jasmintools` CLI structure and naming convention? Fit the proposed `bucket`, `access`, and `policy` namespaces into the existing package rather than creating a parallel interface.

## 11. Suggested implementation sequence

1. Inspect the current `s3jasmintools` package and its CLI, endpoint configuration, and S3 client abstractions.
2. Confirm Ceph/JASMIN policy and principal semantics with a real test tenancy or authoritative service documentation.
3. Implement policy retrieval and safe parsing.
4. Implement policy merge/update helpers with preservation and idempotency tests.
5. Implement high-level named-user grant/revoke operations.
6. Implement anonymous read grant/revoke with strict allow-listing of `ListBucket` and `GetObject`.
7. Add bucket creation only where it fits the existing package and server capabilities.
8. Add dry-run, confirmation, and useful authorization diagnostics.
9. Test all three capability paths using mocks, then validate against a test bucket on the real service.

## Guiding principle

Make common access-management tasks straightforward for end users, but keep the tool conservative: grant only what was requested, preserve policy content it does not own, never permit anonymous writes, and let the Ceph service remain the authority on what each credential can do.
