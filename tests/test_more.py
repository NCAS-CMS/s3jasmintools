"""
Tests for remote text, JSON and HDF5 viewing and pager behaviour.
"""

import io
import json
from unittest.mock import Mock

import fsspec
import pytest

from s3jasmintools.cli import main
from s3jasmintools.more import page_text


@pytest.fixture
def remote_file(tmp_path, monkeypatch):
    """
    Supply an in-memory fsspec object and a two-alias MinIO configuration.
    """

    config = tmp_path / "config.json"
    config.write_text(
        json.dumps({
            "aliases": {
                name: {
                    "url": f"https://{name}.example.org",
                    "accessKey": f"{name}-access",
                    "secretKey": f"{name}-secret",
                }
                for name in ("one", "two")
            }
        }),
        encoding="utf-8",
    )
    filesystem = fsspec.filesystem("memory")
    opener = Mock()

    def store(content, key="file.txt"):
        """
        Store bytes and replace only remote opening, preserving real reads.
        """

        path = f"/s3j-more/{key}"
        filesystem.pipe_file(path, content)
        handle = filesystem.open(path, "rb")
        handle.full_name = key
        opener.return_value = handle
        monkeypatch.setattr(fsspec, "open", opener)
        return ["--config", str(config), "more", f"two/bucket/{key}"]

    return store, opener


def test_text_streams_with_selected_credentials(remote_file, capsys):
    """
    Text is preserved and fsspec uses only the selected alias's credentials.
    """

    store, opener = remote_file
    content = "first\r\ncafé\nlast"
    assert main(store(content.encode(), "a file.txt")) == 0
    assert capsys.readouterr().out == content
    opener.assert_called_once_with(
        "s3://bucket/a file.txt",
        mode="rb",
        key="two-access",
        secret="two-secret",
        client_kwargs={"endpoint_url": "https://two.example.org"},
    )


@pytest.mark.parametrize("key", ["data.json", "data", "data.JSON"])
def test_json_is_pretty_printed(remote_file, capsys, key):
    """
    JSON objects are formatted with or without a JSON extension.
    """

    store, _ = remote_file
    assert main(store(b'{"values":[1,2],"nested":{"ok":true}}', key)) == 0
    assert capsys.readouterr().out == (
        '{\n  "values": [\n    1,\n    2\n  ],\n'
        '  "nested": {\n    "ok": true\n  }\n}\n'
    )


@pytest.mark.parametrize("content", [b"null", b"42", b'"\xc3\xa9"'])
def test_json_scalar_values(remote_file, capsys, content):
    """
    JSON scalar files are formatted, not mistaken for plain text.
    """

    store, _ = remote_file
    assert main(store(content, "scalar.json")) == 0
    assert capsys.readouterr().out == json.dumps(
        json.loads(content), ensure_ascii=False
    ) + "\n"


def test_bracketed_non_json_remains_text(remote_file, capsys):
    """
    Ordinary bracketed text is not rejected as malformed JSON.
    """

    store, _ = remote_file
    assert main(store(b"[notes]\nnot json\n")) == 0
    assert capsys.readouterr().out == "[notes]\nnot json\n"


@pytest.mark.parametrize(
    ("content", "key", "message"),
    [
        (b'{"bad":', "bad.json", "Cannot display"),
        (b"CDF\x01rest", "classic.nc", "Classic NetCDF3"),
        (b"\x00binary", "binary", "Unsupported binary"),
        (b"\xff\xfeinvalid", "invalid.txt", "Cannot display"),
        (b"not hdf5", "bad.nc", "Cannot display"),
    ],
)
def test_invalid_files_report_errors(remote_file, capsys, content, key, message):
    """
    Invalid JSON, unsupported binary files and invalid UTF-8 fail explicitly.
    """

    store, _ = remote_file
    assert main(store(content, key)) == 2
    assert message in capsys.readouterr().err


@pytest.mark.parametrize("key", ["data.nc", "data.h5", "no_extension"])
def test_real_hdf5_metadata_is_dumped(remote_file, capsys, tmp_path, key):
    """
    The actual p5dump implementation reads metadata from a fsspec handle.
    """

    h5py = pytest.importorskip("h5py")
    local = tmp_path / "data.h5"
    with h5py.File(local, "w") as handle:
        handle.attrs["title"] = "remote example"
        handle.create_dataset("temperature", shape=(3,), dtype="f8")
    store, _ = remote_file
    assert main(store(local.read_bytes(), key)) == 0
    output = capsys.readouterr().out
    assert "temperature" in output
    assert "remote example" in output


def test_more_help_does_not_load_configuration(monkeypatch, capsys):
    """
    Wrapper help works without configuration, fsspec calls or s5cmd.
    """

    monkeypatch.setattr(
        "s3jasmintools.more.read_config",
        Mock(side_effect=AssertionError("help must not read configuration")),
    )
    assert main(["more", "--help"]) == 0
    assert "alias/bucket/key" in capsys.readouterr().out


@pytest.mark.parametrize("arguments", [[], ["one/bucket/key", "two/bucket/key"]])
def test_more_requires_exactly_one_path(arguments, capsys):
    """
    Missing or extra paths report usage errors before accessing configuration.
    """

    assert main(["more", *arguments]) == 2
    assert "usage: s3j more" in capsys.readouterr().err


@pytest.mark.parametrize("target", ["unknown/bucket/key", "two/bucket", "two/bucket/"])
def test_invalid_remote_targets(remote_file, capsys, target):
    """
    Unknown aliases and bucket-only paths do not open remote files.
    """

    store, opener = remote_file
    arguments = store(b"text")
    arguments[-1] = target
    assert main(arguments) == 2
    assert "s3j: error:" in capsys.readouterr().err
    opener.assert_not_called()


def test_remote_read_failure(remote_file, capsys):
    """
    Remote authorization or transport failures produce a nonzero result.
    """

    store, opener = remote_file
    arguments = store(b"text")
    opener.side_effect = PermissionError("Access denied")
    assert main(arguments) == 2
    assert "Access denied" in capsys.readouterr().err


def test_real_s3fs_open_receives_endpoint(remote_file, monkeypatch, capsys):
    """
    Real fsspec/s3fs construction passes endpoint options without a network call.
    """

    import s3fs

    original_open = fsspec.open
    store, _ = remote_file
    arguments = store(b"text")
    monkeypatch.setattr(fsspec, "open", original_open)
    handle = io.BytesIO(b"actual fsspec construction\n")
    filesystem_open = Mock(return_value=handle)
    monkeypatch.setattr(s3fs.S3FileSystem, "open", filesystem_open)
    assert main(arguments) == 0
    assert capsys.readouterr().out == "actual fsspec construction\n"
    filesystem_open.assert_called_once()
    assert filesystem_open.call_args.args[0] == "bucket/file.txt"
    assert handle.closed


def test_pager_status_is_preserved(monkeypatch):
    """
    An unsuccessful pager returns its exit status to the caller.
    """

    monkeypatch.setattr("sys.stdout.isatty", Mock(return_value=True))
    process = Mock(stdin=Mock())
    process.wait.return_value = 7
    process.poll.return_value = 7
    monkeypatch.setattr("subprocess.Popen", Mock(return_value=process))
    assert page_text(io.StringIO("page me")) == 7


def test_interactive_output_uses_more(monkeypatch):
    """
    Terminal output is streamed to system more without a shell.
    """

    monkeypatch.setattr("sys.stdout.isatty", Mock(return_value=True))
    destination = Mock()
    process = Mock(stdin=destination)
    process.wait.return_value = 0
    process.poll.return_value = 0
    popen = Mock(return_value=process)
    monkeypatch.setattr("subprocess.Popen", popen)
    assert page_text(io.StringIO("page me\n")) == 0
    assert popen.call_args.args == (["more"],)
    assert "shell" not in popen.call_args.kwargs
    destination.write.assert_called_once_with("page me\n")
    process.terminate.assert_not_called()


def test_early_pager_exit_is_normal(monkeypatch):
    """
    Quitting more early does not turn a broken pipe into an error.
    """

    monkeypatch.setattr("sys.stdout.isatty", Mock(return_value=True))
    destination = Mock()
    destination.write.side_effect = BrokenPipeError
    destination.close.side_effect = BrokenPipeError
    process = Mock(stdin=destination)
    process.wait.return_value = 0
    process.poll.return_value = 0
    monkeypatch.setattr("subprocess.Popen", Mock(return_value=process))
    assert page_text(io.StringIO("page me")) == 0


def test_missing_pager_reports_error(remote_file, monkeypatch, capsys):
    """
    Missing system more is reported clearly rather than silently bypassed.
    """

    store, _ = remote_file
    monkeypatch.setattr("sys.stdout.isatty", Mock(return_value=True))
    monkeypatch.setattr(
        "subprocess.Popen", Mock(side_effect=FileNotFoundError("more not found"))
    )
    assert main(store(b"text")) == 2
    assert "more not found" in capsys.readouterr().err


def test_interrupt_cleans_up_pager(remote_file, monkeypatch):
    """
    Interrupting a read terminates and waits for the pager and returns 130.
    """

    store, _ = remote_file
    monkeypatch.setattr("sys.stdout.isatty", Mock(return_value=True))
    destination = Mock()
    destination.write.side_effect = KeyboardInterrupt
    process = Mock(stdin=destination)
    process.poll.return_value = None
    monkeypatch.setattr("subprocess.Popen", Mock(return_value=process))
    assert main(store(b"text")) == 130
    process.terminate.assert_called_once()
    process.wait.assert_called_once()
