"""
Read remote objects through fsspec and page text or formatted metadata.
"""

import argparse
from collections.abc import Generator
from contextlib import contextmanager, redirect_stdout
import io
import json
from pathlib import PurePosixPath
import shutil
import subprocess
import sys
import tempfile
from typing import BinaryIO, TextIO

from .config import get_endpoint, read_config
from .paths import PathError, resolve_paths


class MoreError(Exception):
    """
    Raised when an object cannot be displayed or the pager cannot run.
    """


@contextmanager
def formatted_file(handle: BinaryIO, path: str) -> Generator[TextIO, None, None]:
    """
    Yield streaming UTF-8 text or a temporary formatted JSON/metadata file.
    """

    header = handle.read(8192)
    handle.seek(0)
    suffix = PurePosixPath(path).suffix.lower()
    if header.startswith((b"CDF\x01", b"CDF\x02", b"CDF\x05")):
        raise MoreError("Classic NetCDF3 is not supported by p5dump; use NetCDF4")

    if header.startswith(b"\x89HDF\r\n\x1a\n") or suffix in {
        ".nc", ".nc4", ".netcdf", ".h5", ".hdf5", ".hdf", ".he5"
    }:
        from pyfive import p5ncdump
        from pyfive.core import InvalidHDF5File

        with tempfile.TemporaryFile(mode="w+", encoding="utf-8") as output:
            try:
                with redirect_stdout(output):
                    p5ncdump(handle)
            except InvalidHDF5File as error:
                raise MoreError(f"Cannot display {path}: {error}") from error
            output.seek(0)
            yield output
        return

    if b"\x00" in header:
        raise MoreError("Unsupported binary file; expected text, JSON or HDF5/NetCDF4")

    with io.TextIOWrapper(handle, encoding="utf-8-sig", newline="") as text:
        if suffix == ".json" or header.lstrip().startswith((b"{", b"[")):
            try:
                document = json.load(text)
            except json.JSONDecodeError:
                if suffix == ".json":
                    raise
                text.seek(0)
            else:
                with tempfile.TemporaryFile(mode="w+", encoding="utf-8") as output:
                    json.dump(document, output, indent=2, ensure_ascii=False)
                    output.write("\n")
                    output.seek(0)
                    yield output
                return
        yield text


def page_text(source: TextIO) -> int:
    """
    Stream to system more on a terminal, or directly to redirected stdout.
    """

    if not sys.stdout.isatty():
        shutil.copyfileobj(source, sys.stdout, length=65536)
        return 0

    process = subprocess.Popen(
        ["more"], stdin=subprocess.PIPE, text=True, encoding="utf-8"
    )
    assert process.stdin is not None
    try:
        try:
            shutil.copyfileobj(source, process.stdin, length=65536)
        except BrokenPipeError:
            pass
        finally:
            try:
                process.stdin.close()
            except BrokenPipeError:
                pass
        return process.wait()
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait()


def run_more_command(arguments: list[str], config_file: str | None) -> int:
    """
    Parse one remote object target and display it with explicit alias credentials.
    """

    parser = argparse.ArgumentParser(
        prog="s3j more",
        description="Page remote text, pretty-printed JSON or p5dump metadata.",
    )
    parser.add_argument("path", help="Remote object in alias/bucket/key notation")
    try:
        options = parser.parse_args(arguments[1:])
    except SystemExit as error:
        return int(error.code or 0)

    aliases = read_config(config_file)
    resolution = resolve_paths([options.path], aliases)
    endpoint = get_endpoint(aliases, resolution.endpoint.name)
    path = resolution.arguments[0]
    bucket, separator, key = path.removeprefix("s3://").partition("/")
    if not bucket or not separator or not key or key.endswith("/"):
        raise PathError("s3j more requires an object path in alias/bucket/key notation")

    try:
        import fsspec
        from botocore.exceptions import BotoCoreError, ClientError
    except ImportError as error:
        raise MoreError("Install s3jasmintools dependencies to use s3j more") from error

    try:
        with fsspec.open(
            path,
            mode="rb",
            key=endpoint.access_key,
            secret=endpoint.secret_key,
            client_kwargs={"endpoint_url": endpoint.url},
        ) as handle:
            with formatted_file(handle, path) as text:
                return page_text(text)
    except BrokenPipeError:
        return 0
    except KeyboardInterrupt:
        return 130
    except ImportError as error:
        raise MoreError("Install s3fs and pyfive to use s3j more") from error
    except (
        OSError, UnicodeError, ValueError, NotImplementedError,
        BotoCoreError, ClientError,
    ) as error:
        raise MoreError(f"Cannot display {options.path}: {error}") from error
