"""
Tests for s5cmd process execution.
"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import shutil
from threading import Thread
from unittest.mock import Mock, patch

import pytest

from s3jasmintools import cli
from s3jasmintools.config import Endpoint
from s3jasmintools.runner import RunnerError, build_environment, run_s5cmd


def test_environment_overrides_only_credentials():
    """
    Endpoint credentials should be supplied only through subprocess environment.
    """

    endpoint = Endpoint("jasmin", "https://objects", "access", "secret")
    environment = build_environment(endpoint)

    assert environment["AWS_ACCESS_KEY_ID"] == "access"
    assert environment["AWS_SECRET_ACCESS_KEY"] == "secret"


@patch("s3jasmintools.runner.subprocess.run")
@patch("s3jasmintools.runner.shutil.which", return_value="/usr/bin/s5cmd")
def test_argument_order_and_exit_status(mock_which, mock_run):
    """
    Endpoint and arguments should be ordered correctly and status preserved.
    """

    mock_run.return_value.returncode = 7
    endpoint = Endpoint("jasmin", "https://objects", "access", "secret")

    result = run_s5cmd(["ls", "s3://bucket/"], endpoint)

    assert result == 7
    command = mock_run.call_args.args[0]
    assert command == [
        "/usr/bin/s5cmd",
        "--endpoint-url",
        "https://objects",
        "ls",
        "s3://bucket/",
    ]
    mock_which.assert_called_once_with("s5cmd")


@patch("s3jasmintools.runner.shutil.which", return_value=None)
def test_missing_executable(mock_which):
    """
    A missing s5cmd executable should produce a clear error.
    """

    endpoint = Endpoint("jasmin", "https://objects", "access", "secret")

    with pytest.raises(RunnerError, match="s5cmd was not found"):
        run_s5cmd(["ls", "s3://bucket/"], endpoint)


@pytest.mark.parametrize("arguments", [["ls"], ["--json=false", "ls"]])
def test_bucket_listing_formats_lines_and_preserves_errors(
    tmp_path, monkeypatch, capfdbinary, arguments
):
    """
    Bucket output is streamed in directory style without hiding errors.
    """

    executable = tmp_path / "s5cmd"
    executable.write_text(
        "#!/usr/bin/env python3\n"
        "import sys\n"
        "print('2026/12/12 08:51:54  s3://dyamond-5k', flush=True)\n"
        "print('2026/12/09 09:47:25  s3://stac', flush=True)\n"
        "print('other output', flush=True)\n"
        "print('listing failed', file=sys.stderr, flush=True)\n"
        "sys.exit(7)\n",
        encoding="utf-8",
    )
    executable.chmod(0o755)
    monkeypatch.setattr(
        "s3jasmintools.runner.shutil.which", Mock(return_value=str(executable))
    )
    endpoint = Endpoint("jasmin", "https://objects", "access", "secret")

    result = run_s5cmd(arguments, endpoint, bucket_listing=True)

    output = capfdbinary.readouterr()
    assert result == 7
    assert output.out == (
        b" " * 34 + b"BKT  dyamond-5k/\n"
        + b" " * 34 + b"BKT  stac/\n"
        + b"other output\n"
    )
    assert output.err == b"listing failed\n"


@pytest.mark.parametrize(
    ("arguments", "expected"),
    [
        (["du", "--exclude", "--json", "s3://nc-data/*"],
         b"744.4 Gbytes in 526 objects: ncsim/nc-data\nother output\n"),
        (["--json=false", "du", "s3://nc-data/*"],
         b"744.4 Gbytes in 526 objects: ncsim/nc-data\nother output\n"),
        (["--profile", "du", "--json", "du", "s3://nc-data/*"],
         b"744.4G bytes in 526 objects: s3://nc-data/*\nother output\n"),
    ],
)
def test_du_output_preserves_status_and_other_output(
    tmp_path, monkeypatch, capfdbinary, arguments, expected
):
    """
    Format only text summaries while retaining errors, status and JSON output.
    """

    executable = tmp_path / "s5cmd"
    executable.write_text(
        "#!/usr/bin/env python3\n"
        "import sys\n"
        "print('744.4G bytes in 526 objects: s3://nc-data/*')\n"
        "print('other output')\n"
        "print('operation failed', file=sys.stderr)\n"
        "sys.exit(7)\n",
        encoding="utf-8",
    )
    executable.chmod(0o755)
    monkeypatch.setattr(
        "s3jasmintools.runner.shutil.which", Mock(return_value=str(executable))
    )
    endpoint = Endpoint("ncsim", "https://objects", "access", "secret")

    result = run_s5cmd(arguments, endpoint, du_target="ncsim/nc-data")

    output = capfdbinary.readouterr()
    assert result == 7
    assert output.out == expected
    assert output.err == b"operation failed\n"


@pytest.mark.parametrize(
    ("tty", "no_color", "arguments", "native", "expected"),
    [
        (True, None, ["du", "s3://data/folder/*"],
         b"3.5K bytes in 2 objects: s3://data/folder/*\n",
         b"3.5 Kbytes in 2 objects: \x1b[36mncsim\x1b[0m/"
         b"\x1b[35mdata\x1b[0m/folder\n"),
        (False, None, ["du", "s3://data/folder/*"],
         b"3.5K bytes in 2 objects: s3://data/folder/*\n",
         b"3.5 Kbytes in 2 objects: ncsim/data/folder\n"),
        (True, "1", ["du", "s3://data/folder/*"],
         b"3.5K bytes in 2 objects: s3://data/folder/*\n",
         b"3.5 Kbytes in 2 objects: ncsim/data/folder\n"),
        (True, None, ["--json", "du", "s3://data/folder/*"],
         b'{"source":"s3://data/folder/*","size":3584}\n',
         b'{"source":"s3://data/folder/*","size":3584}\n'),
    ],
)
def test_du_colours_only_interactive_text(
    tmp_path, monkeypatch, capfdbinary, tty, no_color, arguments, native, expected
):
    """
    Use distinct colours only for interactive, non-JSON output.
    """

    executable = tmp_path / "s5cmd"
    executable.write_text(
        "#!/usr/bin/env python3\nimport sys\n"
        f"sys.stdout.buffer.write({native!r})\n",
        encoding="utf-8",
    )
    executable.chmod(0o755)
    monkeypatch.setattr("s3jasmintools.runner.shutil.which", Mock(return_value=str(executable)))
    monkeypatch.setattr("sys.stdout.isatty", Mock(return_value=tty))
    if no_color is None:
        monkeypatch.delenv("NO_COLOR", raising=False)
    else:
        monkeypatch.setenv("NO_COLOR", no_color)
    endpoint = Endpoint("ncsim", "https://objects", "access", "secret")

    assert run_s5cmd(arguments, endpoint, du_target="ncsim/data/folder") == 0
    assert capfdbinary.readouterr().out == expected


def test_bucket_listing_colours_bucket_names_on_a_terminal(
    tmp_path, monkeypatch, capfdbinary
):
    """
    Bucket listings distinguish bucket names without colouring the separator.
    """

    executable = tmp_path / "s5cmd"
    executable.write_text(
        "#!/usr/bin/env python3\n"
        "print('2026/12/12 08:51:54  s3://data')\n",
        encoding="utf-8",
    )
    executable.chmod(0o755)
    monkeypatch.setattr("s3jasmintools.runner.shutil.which", Mock(return_value=str(executable)))
    monkeypatch.setattr("sys.stdout.isatty", Mock(return_value=True))
    monkeypatch.delenv("NO_COLOR", raising=False)
    endpoint = Endpoint("ncsim", "https://objects", "access", "secret")

    assert run_s5cmd(["ls"], endpoint, bucket_listing=True) == 0
    assert capfdbinary.readouterr().out == (
        b" " * 34 + b"BKT  \x1b[35mdata\x1b[0m/\n"
    )


def test_bucket_listing_with_s5cmd_and_local_s3(monkeypatch, capfdbinary):
    """
    Verify real s5cmd bucket output against a local S3 response.
    """

    if shutil.which("s5cmd") is None:
        pytest.skip("s5cmd is not installed")

    class BucketResponse(BaseHTTPRequestHandler):
        """
        Serve a minimal ListBuckets response.
        """

        def do_GET(self):
            """
            Return two buckets without contacting an object store.
            """

            body = (
                b'<?xml version="1.0" encoding="UTF-8"?>'
                b'<ListAllMyBucketsResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">'
                b"<Buckets>"
                b"<Bucket><Name>dyamond-5k</Name>"
                b"<CreationDate>2026-12-12T08:51:54Z</CreationDate></Bucket>"
                b"<Bucket><Name>stac</Name>"
                b"<CreationDate>2026-12-09T09:47:25Z</CreationDate></Bucket>"
                b"</Buckets></ListAllMyBucketsResult>"
            )
            self.send_response(200)
            self.send_header("Content-Type", "application/xml")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format, *args):
            """
            Suppress HTTP server request logging.
            """

    monkeypatch.delenv("AWS_PROFILE", raising=False)
    monkeypatch.delenv("AWS_SESSION_TOKEN", raising=False)
    monkeypatch.setenv("AWS_REGION", "us-east-1")
    monkeypatch.setenv("AWS_EC2_METADATA_DISABLED", "true")
    server = ThreadingHTTPServer(("127.0.0.1", 0), BucketResponse)
    thread = Thread(target=server.serve_forever)
    thread.start()
    try:
        endpoint = Endpoint(
            "jasmin", f"http://127.0.0.1:{server.server_port}", "access", "secret"
        )
        monkeypatch.setattr(cli, "read_config", Mock(return_value={"jasmin": endpoint}))
        result = run_s5cmd(["ls"], endpoint, bucket_listing=True)
        output = capfdbinary.readouterr()
        assert result == 0
        assert output.out == b" " * 34 + b"BKT  dyamond-5k/\n" + b" " * 34 + b"BKT  stac/\n"
        assert output.err == b""
        assert cli.main(["ls", "jasmin/"]) == 0
    finally:
        server.shutdown()
        server.server_close()
        thread.join()

    output = capfdbinary.readouterr()
    assert output.out == b" " * 34 + b"BKT  dyamond-5k/\n" + b" " * 34 + b"BKT  stac/\n"
    assert output.err == b""


@pytest.mark.parametrize("option", ["--json", "--json=true", "--show-fullpath"])
@patch("s3jasmintools.runner.subprocess.run")
@patch("s3jasmintools.runner.shutil.which", return_value="/usr/bin/s5cmd")
def test_bucket_listing_preserves_native_output_options(mock_which, mock_run, option):
    """
    Structured and full-path listing output must remain s5cmd's native output.
    """

    mock_run.return_value.returncode = 0
    endpoint = Endpoint("jasmin", "https://objects", "access", "secret")

    assert run_s5cmd([option, "ls"], endpoint, bucket_listing=True) == 0
    assert mock_run.call_args.kwargs.get("stdout") is None
    mock_which.assert_called_once_with("s5cmd")
