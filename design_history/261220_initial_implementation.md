# Initial implementation choices

The implementation uses the standard library `argparse` patterns rather than
Typer.
This keeps the package lightweight and preserves native s5cmd argument pass
through.

The initial implementation includes alias completion and reserves the
`completion.py` module for later dynamic completion.
Bucket and object completion are deferred until boto3 is integrated.

The package is named `s3jasmintools`, while the executable is named `s3j`.
Credentials remain in subprocess environment variables and never become
command-line arguments.
