"""
Sphinx configuration for s3jasmintools.
"""

import os
import sys

sys.path.insert(0, os.path.abspath(".."))

project = "s3jasmintools"
copyright = "2026"
author = "s3jasmintools contributors"
release = "0.1.0"

extensions = ["myst_parser"]
source_suffix = {".md": "markdown"}
templates_path = ["_templates"]
exclude_patterns = ["_build", "Thumbs.db", ".DS_Store"]
