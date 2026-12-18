# Copyright 2026 Scheherazade
# SPDX-License-Identifier: Apache-2.0
"""Sphinx configuration for the discoherence API reference."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from discoherence import __version__

project = "discoherence"
author = "Scheherazade"
copyright = "2026 Scheherazade"  # noqa: A001
release = __version__
version = __version__
extensions = ["sphinx.ext.autodoc", "sphinx.ext.napoleon", "sphinx.ext.intersphinx"]
intersphinx_mapping = {"python": ("https://docs.python.org/3", None)}
html_theme = "furo"
exclude_patterns = ["_build"]
autodoc_typehints = "description"
