"""
Sphinx configuration for s3jtools.
"""

import os
import sys

sys.path.insert(0, os.path.abspath(".."))

project = "s3jtools"
copyright = "2026"
author = "s3jtools contributors"
release = "0.1.0"

extensions = ["myst_parser"]
source_suffix = {".md": "markdown"}
templates_path = ["_templates"]
exclude_patterns = ["_build", "Thumbs.db", ".DS_Store"]
