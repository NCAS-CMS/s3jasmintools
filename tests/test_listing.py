"""
Tests for POSIX-like bucket and folder listing targets.
"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import shutil
from threading import Thread
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit
from xml.sax.saxutils import escape

from botocore import UNSIGNED
from botocore.exceptions import ClientError
import pytest

from s3jasmintools import cli
from s3jasmintools.config import ConfigError, Endpoint
from s3jasmintools.listing import prepare_listing


@pytest.fixture
def endpoint():
    """
    Return an endpoint with test credentials.
    """

    return Endpoint("jasmin", "https://objects", "access", "secret")


@pytest.mark.parametrize(
    ("arguments", "expected"),
    [
        (["du", "s3://bucket"], ["du", "s3://bucket/*"]),
        (["du", "s3://bucket/"], ["du", "s3://bucket/*"]),
        (["ls", "s3://bucket"], ["ls", "s3://bucket/"]),
        (["ls", "s3://bucket/folder/"], ["ls", "s3://bucket/folder/"]),
        (["du", "s3://bucket/folder/*"], ["du", "s3://bucket/folder/*"]),
        (["cp", "s3://bucket/folder", "."], ["cp", "s3://bucket/folder", "."]),
        (["du", "--version-id", "v1", "s3://bucket/file"],
         ["du", "--version-id", "v1", "s3://bucket/file"]),
    ],
)
def test_targets_that_do_not_require_a_probe(endpoint, monkeypatch, arguments, expected):
    """
    Buckets, explicit patterns and unrelated operations need no folder probe.
    """

    client = Mock()
    monkeypatch.setattr("s3jasmintools.listing.boto3.client", client)
    assert prepare_listing(arguments, endpoint) == expected
    client.assert_not_called()


@pytest.mark.parametrize(
    ("arguments", "expected"),
    [
        (["ls", "s3://bucket/folder"], ["ls", "s3://bucket/folder/"]),
        (["du", "s3://bucket/folder"], ["du", "s3://bucket/folder/*"]),
        (["du", "s3://bucket/folder/"], ["du", "s3://bucket/folder/*"]),
        (["du", "--exclude", "tmp*", "s3://bucket/folder"],
         ["du", "--exclude", "tmp*", "s3://bucket/folder/*"]),
    ],
)
def test_nonempty_folder_expands_with_one_bounded_request(
    endpoint, monkeypatch, arguments, expected
):
    """
    A descendant makes both slash forms refer to folder contents.
    """

    client = Mock()
    client.list_objects_v2.return_value = {"Contents": [{"Key": "folder/file"}]}
    monkeypatch.setattr("s3jasmintools.listing.boto3.client", Mock(return_value=client))
    assert prepare_listing(arguments, endpoint) == expected
    client.list_objects_v2.assert_called_once_with(
        Bucket="bucket", Prefix="folder/", StartAfter="folder/", MaxKeys=1
    )


@pytest.mark.parametrize("command", ["ls", "du"])
def test_empty_object_is_not_treated_as_a_folder(endpoint, monkeypatch, command):
    """
    Without descendants, an ordinary empty object remains an object.
    """

    client = Mock()
    client.list_objects_v2.return_value = {}
    monkeypatch.setattr("s3jasmintools.listing.boto3.client", Mock(return_value=client))
    arguments = [command, "s3://bucket/empty"]
    assert prepare_listing(arguments, endpoint) == arguments


def test_folder_probe_respects_connection_options(endpoint, monkeypatch):
    """
    The detection request uses the selected endpoint and s5cmd connection flags.
    """

    client = Mock()
    client.list_objects.return_value = {"Contents": [{"Key": "folder/file"}]}
    create = Mock(return_value=client)
    monkeypatch.setattr("s3jasmintools.listing.boto3.client", create)
    arguments = [
        "--profile", "du", "--endpoint-url", "https://override",
        "--no-sign-request", "--no-verify-ssl", "--use-list-objects-v1",
        "--request-payer", "requester", "du", "s3://bucket/folder",
    ]
    assert prepare_listing(arguments, endpoint)[-1] == "s3://bucket/folder/*"
    assert create.call_args.kwargs["endpoint_url"] == "https://override"
    assert create.call_args.kwargs["verify"] is False
    assert create.call_args.kwargs["config"].signature_version == UNSIGNED
    client.list_objects.assert_called_once_with(
        Bucket="bucket", Prefix="folder/", Marker="folder/", MaxKeys=1,
        RequestPayer="requester",
    )


def test_versions_use_version_listing(endpoint, monkeypatch):
    """
    A prefix containing only noncurrent versions is still a folder.
    """

    client = Mock()
    client.list_object_versions.return_value = {"Versions": [{"Key": "folder/file"}]}
    monkeypatch.setattr("s3jasmintools.listing.boto3.client", Mock(return_value=client))
    assert prepare_listing(
        ["du", "--all-versions", "s3://bucket/folder"], endpoint
    ) == ["du", "--all-versions", "s3://bucket/folder/*"]
    client.list_object_versions.assert_called_once_with(
        Bucket="bucket", Prefix="folder/", KeyMarker="folder/", MaxKeys=1
    )


def test_dry_run_does_not_query_folder(endpoint, monkeypatch, capsys):
    """
    Dry runs avoid network requests and explain the unchanged target.
    """

    client = Mock()
    monkeypatch.setattr("s3jasmintools.listing.boto3.client", client)
    arguments = ["--dry-run", "du", "s3://bucket/folder"]
    assert prepare_listing(arguments, endpoint) == arguments
    assert "folder detection skipped" in capsys.readouterr().err
    client.assert_not_called()


@pytest.mark.parametrize("flag", ["-r", "--recursive", "--recursive=true"])
@pytest.mark.parametrize("path", ["jasmin/bucket", "jasmin/bucket/"])
def test_recursive_bucket_listing(endpoint, monkeypatch, flag, path):
    """
    Recursive bucket listings pass a wildcard to s5cmd without a probe.
    """

    client = Mock()
    monkeypatch.setattr("s3jasmintools.listing.boto3.client", client)
    monkeypatch.setattr(cli, "read_config", Mock(return_value={"jasmin": endpoint}))
    runner = Mock(return_value=0)
    monkeypatch.setattr(cli, "run_s5cmd", runner)

    assert cli.main(["ls", flag, path]) == 0
    runner.assert_called_once_with(
        ["ls", "--humanize", "s3://bucket/*"], endpoint, bucket_listing=False
    )
    client.assert_not_called()


def test_recursive_endpoint_listing_is_rejected(endpoint, monkeypatch, capsys):
    """
    Recursing across an entire endpoint is not supported.
    """

    monkeypatch.setattr(cli, "read_config", Mock(return_value={"jasmin": endpoint}))
    runner = Mock()
    monkeypatch.setattr(cli, "run_s5cmd", runner)
    assert cli.main(["ls", "-r", "jasmin/"]) == 2
    assert "bucket or folder" in capsys.readouterr().err
    runner.assert_not_called()


def test_recursive_option_does_not_consume_global_retry_or_exclude(
    endpoint, monkeypatch
):
    """
    Global -r and a literal option value are distinct from ls -r.
    """

    monkeypatch.setattr(cli, "read_config", Mock(return_value={"jasmin": endpoint}))
    runner = Mock(return_value=0)
    monkeypatch.setattr(cli, "run_s5cmd", runner)
    assert cli.main([
        "-r", "3", "ls", "--exclude", "-r", "--recursive", "jasmin/bucket/"
    ]) == 0
    runner.assert_called_once_with(
        ["-r", "3", "ls", "--humanize", "--exclude", "-r", "s3://bucket/*"],
        endpoint, bucket_listing=False,
    )


@pytest.mark.parametrize(
    ("arguments", "expected"),
    [
        (["ls", "--recursive=false", "jasmin/bucket/"],
         ["ls", "--humanize", "s3://bucket/"]),
        (["ls", "--recursive", "--recursive=false", "jasmin/bucket/"],
         ["ls", "--humanize", "s3://bucket/"]),
        (["ls", "-r", "jasmin/bucket/folder/*"],
         ["ls", "--humanize", "s3://bucket/folder/*"]),
        (["ls", "--exclude", "--recursive", "jasmin/bucket/"],
         ["ls", "--humanize", "--exclude", "--recursive", "s3://bucket/"]),
    ],
)
def test_recursive_option_preserves_explicit_arguments(
    endpoint, monkeypatch, arguments, expected
):
    """
    Preserve false flags, wildcard targets, and literal option values.
    """

    monkeypatch.setattr(cli, "read_config", Mock(return_value={"jasmin": endpoint}))
    runner = Mock(return_value=0)
    monkeypatch.setattr(cli, "run_s5cmd", runner)
    assert cli.main(arguments) == 0
    runner.assert_called_once_with(expected, endpoint, bucket_listing=False)


def test_invalid_recursive_value_is_reported(capsys):
    """
    Invalid recursive values are reported rather than silently ignored.
    """

    assert cli.main(["ls", "--recursive=maybe", "jasmin/bucket"]) == 2
    assert "Invalid value for --recursive" in capsys.readouterr().err


def test_recursive_help_is_visible(monkeypatch, capsys):
    """
    The wrapper advertises its recursive option alongside native ls help.
    """

    native_help = Mock(return_value=0)
    monkeypatch.setattr("s3jasmintools.runner.run_s5cmd_help", native_help)
    assert cli.main(["ls", "--help"]) == 0
    output = capsys.readouterr().out
    assert "--recursive" in output
    assert "--raw-bytes" in output
    native_help.assert_called_once_with(["ls", "--help"])


@pytest.mark.parametrize(
    ("arguments", "expected", "bucket_listing"),
    [
        (["ls", "jasmin/bucket"], ["ls", "--humanize", "s3://bucket/"], False),
        (["ls", "--raw-bytes", "jasmin/bucket"], ["ls", "s3://bucket/"], False),
        (["ls", "jasmin/bucket", "--raw-bytes"], ["ls", "s3://bucket/"], False),
        (["ls", "--raw-bytes=false", "jasmin/bucket"],
         ["ls", "--humanize", "s3://bucket/"], False),
        (["ls", "-H", "jasmin/bucket"], ["ls", "--humanize", "s3://bucket/"], False),
        (["ls", "--humanize=false", "jasmin/bucket"], ["ls", "s3://bucket/"], False),
        (["ls", "--raw-bytes", "--humanize", "jasmin/bucket"],
         ["ls", "--humanize", "s3://bucket/"], False),
        (["ls", "--exclude", "--raw-bytes", "jasmin/bucket"],
         ["ls", "--humanize", "--exclude", "--raw-bytes", "s3://bucket/"], False),
        (["--json", "ls", "jasmin/bucket"], ["--json", "ls", "s3://bucket/"], False),
        (["--json=false", "ls", "jasmin/bucket"],
         ["--json=false", "ls", "--humanize", "s3://bucket/"], False),
        (["--profile", "ls", "--json", "ls", "jasmin/bucket"],
         ["--profile", "ls", "--json", "ls", "s3://bucket/"], False),
        (["ls", "--show-fullpath", "jasmin/bucket"],
         ["ls", "--show-fullpath", "s3://bucket/"], False),
        (["ls", "--show-fullpath=false", "jasmin/bucket"],
         ["ls", "--humanize", "--show-fullpath=false", "s3://bucket/"], False),
        (["ls", "--raw-bytes", "jasmin/"], ["ls"], True),
        (["ls", "jasmin/"], ["ls", "--humanize"], True),
        (["ls", "--", "jasmin/bucket/*"],
         ["ls", "--humanize", "--", "s3://bucket/*"], False),
    ],
)
def test_ls_size_options(endpoint, monkeypatch, arguments, expected, bucket_listing):
    """
    Default to human-readable sizes while preserving explicit options and targets.
    """

    monkeypatch.setattr(cli, "read_config", Mock(return_value={"jasmin": endpoint}))
    runner = Mock(return_value=0)
    monkeypatch.setattr(cli, "run_s5cmd", runner)
    assert cli.main(arguments) == 0
    runner.assert_called_once_with(expected, endpoint, bucket_listing=bucket_listing)


@pytest.mark.parametrize("option", ["--raw-bytes=maybe", "--humanize=maybe"])
def test_ls_invalid_size_options_are_reported(option, capsys):
    """
    Invalid boolean size options fail before contacting an endpoint.
    """

    assert cli.main(["ls", option, "jasmin/bucket"]) == 2
    assert "Invalid value" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("arguments", "expected"),
    [
        (["du", "jasmin/bucket"], ["du", "--humanize", "s3://bucket/*"]),
        (["du", "--raw-bytes", "jasmin/bucket"], ["du", "s3://bucket/*"]),
        (["du", "jasmin/bucket", "--raw-bytes"], ["du", "s3://bucket/*"]),
        (["du", "--raw-bytes", "--raw-bytes=false", "jasmin/bucket"],
         ["du", "--humanize", "s3://bucket/*"]),
        (["-r", "3", "du", "--group", "--raw-bytes", "jasmin/bucket"],
         ["-r", "3", "du", "--group", "s3://bucket/*"]),
        (["--json", "du", "--raw-bytes=false", "jasmin/bucket/*"],
         ["--json", "du", "--humanize", "s3://bucket/*"]),
        (["--profile", "du", "--json", "du", "jasmin/bucket/*"],
         ["--profile", "du", "--json", "du", "--humanize", "s3://bucket/*"]),
        (["du", "--exclude", "--raw-bytes", "jasmin/bucket"],
         ["du", "--humanize", "--exclude", "--raw-bytes", "s3://bucket/*"]),
        (["du", "--exclude", "--json", "jasmin/bucket"],
         ["du", "--humanize", "--exclude", "--json", "s3://bucket/*"]),
        (["du", "--version-id", "--raw-bytes", "jasmin/bucket/file"],
         ["du", "--humanize", "--version-id", "--raw-bytes", "s3://bucket/file"]),
        (["du", "--", "jasmin/bucket/*"],
         ["du", "--humanize", "--", "s3://bucket/*"]),
    ],
)
def test_du_output_options(endpoint, monkeypatch, arguments, expected):
    """
    Translate du formatting options without consuming unrelated arguments.
    """

    monkeypatch.setattr(cli, "read_config", Mock(return_value={"jasmin": endpoint}))
    runner = Mock(return_value=0)
    monkeypatch.setattr(cli, "run_s5cmd", runner)
    assert cli.main(arguments) == 0
    target = next(argument for argument in arguments if argument.startswith("jasmin/"))
    runner.assert_called_once_with(
        expected, endpoint, bucket_listing=False, du_target=target
    )


@pytest.mark.parametrize("option", ["--humanize", "-H", "--raw-bytes=maybe"])
def test_du_rejects_replaced_or_invalid_options(option, capsys):
    """
    Reject replaced flags and malformed raw-bytes boolean values.
    """

    assert cli.main(["du", option, "jasmin/bucket"]) == 2
    assert "--raw-bytes" in capsys.readouterr().err


def test_du_help_describes_wrapper_options(capsys):
    """
    Show the wrapper's actual du options without requiring configuration.
    """

    assert cli.main(["du", "--help"]) == 0
    output = capsys.readouterr().out
    assert "--raw-bytes" in output
    assert "--humanize" not in output
    assert "human-readable" in output


def test_folder_probe_error_is_reported(endpoint, monkeypatch, capsys):
    """
    A failed folder lookup must not silently produce a misleading result.
    """

    client = Mock()
    client.list_objects_v2.side_effect = ClientError(
        {"Error": {"Code": "AccessDenied", "Message": "denied"}}, "ListObjectsV2"
    )
    monkeypatch.setattr("s3jasmintools.listing.boto3.client", Mock(return_value=client))
    with pytest.raises(ConfigError, match="Could not check folder contents.*AccessDenied"):
        prepare_listing(["ls", "s3://bucket/folder"], endpoint)

    monkeypatch.setattr(cli, "read_config", Mock(return_value={"jasmin": endpoint}))
    runner = Mock()
    monkeypatch.setattr(cli, "run_s5cmd", runner)
    assert cli.main(["ls", "jasmin/bucket/folder"]) == 2
    assert "Could not check folder contents" in capsys.readouterr().err
    runner.assert_not_called()


def test_real_s5cmd_against_local_s3(monkeypatch, capfd):
    """
    Verify actual s5cmd results for buckets, prefixes, and empty objects.
    """

    if shutil.which("s5cmd") is None:
        pytest.skip("s5cmd is not installed")

    class ObjectResponse(BaseHTTPRequestHandler):
        """
        Serve a minimal S3 object listing with an implicit folder.
        """

        def do_GET(self):
            """
            Filter objects by S3 prefix, marker, and optional delimiter.
            """

            query = parse_qs(urlsplit(self.path).query)
            prefix = query.get("prefix", [""])[0]
            marker = query.get("start-after", query.get("marker", [""]))[0]
            delimiter = query.get("delimiter", [""])[0]
            limit = int(query.get("max-keys", ["1000"])[0])
            objects = {
                "empty": 0, "folder": 9, "folder/": 0,
                "folder/a": 1536, "folder/sub/b": 2048,
                "huge.nc": 600782654, "sp ace:é": 42,
            }
            entries = []
            prefixes = set()
            for key, size in sorted(objects.items()):
                if not key.startswith(prefix) or key <= marker:
                    continue
                remainder = key[len(prefix):]
                if delimiter and delimiter in remainder:
                    prefixes.add(prefix + remainder.split(delimiter, 1)[0] + delimiter)
                else:
                    storage_class = "GLACIER" if key == "folder/sub/b" else "STANDARD"
                    entries.append(
                        "<Contents>"
                        f"<Key>{escape(key)}</Key><Size>{size}</Size>"
                        "<LastModified>2026-01-01T00:00:00.000Z</LastModified>"
                        f'<ETag>"test"</ETag><StorageClass>{storage_class}</StorageClass>'
                        "</Contents>"
                    )
            entries.extend(
                f"<CommonPrefixes><Prefix>{escape(item)}</Prefix></CommonPrefixes>"
                for item in sorted(prefixes)
            )
            body = (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">'
                f"<Name>bucket</Name><Prefix>{escape(prefix)}</Prefix>"
                "<IsTruncated>false</IsTruncated>"
                + "".join(entries[:limit])
                + "</ListBucketResult>"
            ).encode()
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
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("AWS_EC2_METADATA_DISABLED", "true")
    server = ThreadingHTTPServer(("127.0.0.1", 0), ObjectResponse)
    thread = Thread(target=server.serve_forever)
    thread.start()
    try:
        endpoint = Endpoint(
            "jasmin", f"http://127.0.0.1:{server.server_port}", "access", "secret"
        )
        monkeypatch.setattr(cli, "read_config", Mock(return_value={"jasmin": endpoint}))

        def run(*arguments):
            """
            Run the wrapper and return its captured output.
            """

            assert cli.main(list(arguments)) == 0
            captured = capfd.readouterr()
            assert captured.err == ""
            return captured.out

        assert run("du", "jasmin/bucket").endswith(": jasmin/bucket\n")
        assert run("du", "jasmin/bucket/*").endswith(": jasmin/bucket/*\n")
        folder_usage = run("du", "--raw-bytes", "jasmin/bucket/folder/*")
        assert folder_usage == "3584 bytes in 2 objects: jasmin/bucket/folder/*\n"
        assert run("du", "--raw-bytes", "jasmin/bucket/folder") == (
            "3584 bytes in 2 objects: jasmin/bucket/folder\n"
        )
        assert run("du", "--raw-bytes", "jasmin/bucket/folder/") == (
            "3584 bytes in 2 objects: jasmin/bucket/folder/\n"
        )
        human_usage = run("du", "jasmin/bucket/folder/*")
        assert human_usage == "3.5 Kbytes in 2 objects: jasmin/bucket/folder/*\n"
        assert sorted(run("du", "--raw-bytes", "--group", "jasmin/bucket/folder").splitlines()) == [
            "1536 bytes in 1 objects: jasmin/bucket/folder [STANDARD]",
            "2048 bytes in 1 objects: jasmin/bucket/folder [GLACIER]",
        ]
        assert run("du", "--raw-bytes", "jasmin/bucket/sp ace:é") == (
            "42 bytes in 1 objects: jasmin/bucket/sp ace:é\n"
        )
        json_usage = run("--json", "du", "jasmin/bucket/folder/*")
        assert cli.run_s5cmd(["--json", "du", "--humanize", "s3://bucket/folder/*"], endpoint) == 0
        native_output = capfd.readouterr()
        assert native_output.err == ""
        assert json_usage == native_output.out
        assert run("ls", "jasmin/bucket/folder") == run("ls", "jasmin/bucket/folder/")
        human_ls = run("ls", "jasmin/bucket/folder/*")
        raw_ls = run("ls", "--raw-bytes", "jasmin/bucket/folder/*")
        assert "1.5K" in human_ls
        assert "1536" in raw_ls
        assert run("ls", "--humanize", "jasmin/bucket/folder/*") == human_ls
        assert run("ls", "--raw-bytes", "-r", "jasmin/bucket/folder") == raw_ls
        big_human = next(
            line for line in run("ls", "jasmin/bucket/").splitlines()
            if line.endswith("huge.nc")
        )
        big_raw = next(
            line for line in run("ls", "--raw-bytes", "jasmin/bucket/").splitlines()
            if line.endswith("huge.nc")
        )
        assert "573.0M" in big_human
        assert "600782654" in big_raw
        json_ls = run("--json", "ls", "jasmin/bucket/folder/*")
        assert cli.run_s5cmd(["--json", "ls", "s3://bucket/folder/*"], endpoint) == 0
        native_json = capfd.readouterr()
        assert native_json.err == ""
        assert json_ls == native_json.out
        fullpath_ls = run("ls", "--show-fullpath", "jasmin/bucket/folder/*")
        assert cli.run_s5cmd(
            ["ls", "--show-fullpath", "s3://bucket/folder/*"], endpoint
        ) == 0
        native_fullpath = capfd.readouterr()
        assert native_fullpath.err == ""
        assert fullpath_ls == native_fullpath.out
        assert "0 bytes in 1 objects" in run("du", "--raw-bytes", "jasmin/bucket/empty")
        recursive = run("ls", "jasmin/bucket/folder/*")
        assert "sub/b" in recursive
        assert run("ls", "-r", "jasmin/bucket/folder") == recursive
        assert run("ls", "--recursive", "jasmin/bucket/folder/") == recursive
        assert run("ls", "-r", "jasmin/bucket") == run("ls", "jasmin/bucket/*")
        assert run("ls", "-r", "jasmin/bucket/empty") == run("ls", "jasmin/bucket/empty")
        assert run("--json", "ls", "-r", "jasmin/bucket/folder/") == run(
            "--json", "ls", "jasmin/bucket/folder/*"
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
