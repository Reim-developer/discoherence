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

extensions = [
    "sphinx.ext.autodoc",
    "sphinx.ext.intersphinx",
    "sphinx.ext.napoleon",
    "sphinx.ext.viewcode",
    "sphinx_copybutton",
    "sphinx_design",
    "myst_parser",
]
intersphinx_mapping = {"python": ("https://docs.python.org/3", None)}

# Prose pages may be Markdown (MyST) or reStructuredText; the API
# reference stays one .rst file per class. Markdown pages use the
# same directives and roles, including sphinx-design cards and
# Octicons, so explanations carry icons in either format.
source_suffix = {".rst": "restructuredtext", ".md": "markdown"}
myst_enable_extensions = ["colon_fence", "deflist", "tasklist"]
myst_heading_anchors = 3

# The annotated signature is the contract: keep every type in the
# signature itself, where the Python domain syntax-highlights it,
# instead of moving types into a parameter list in the body.
autodoc_typehints = "signature"
autodoc_preserve_defaults = True
autodoc_member_order = "bysource"
python_use_unqualified_type_names = True

html_theme = "furo"
html_title = f"discoherence {__version__}"
html_logo = "_static/logo.svg"
html_favicon = "_static/logo.svg"
html_static_path = ["_static"]
html_css_files = ["custom.css"]
html_baseurl = "https://reim-developer.github.io/discoherence/"
html_theme_options = {
    "source_repository": "https://github.com/Reim-developer/discoherence/",
    "source_branch": "master",
    "source_directory": "docs/",
    "navigation_with_keys": True,
    "light_css_variables": {
        "color-brand-primary": "#5865f2",
        "color-brand-content": "#4752c4",
        "color-api-background": "#f2f4ff",
        "color-api-background-hover": "#e6eaff",
        "color-api-name": "#4752c4",
        "color-api-pre-name": "#6b7280",
        "color-api-paren": "#6b7280",
        "color-inline-code-background": "#eef0ff",
        "font-stack": (
            "Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', "
            "Roboto, 'Helvetica Neue', Arial, sans-serif"
        ),
        "font-stack--monospace": (
            "'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, "
            "Consolas, 'Liberation Mono', monospace"
        ),
        "api-font-size": "0.92rem",
        "disco-sig-keyword": "#d73a49",
        "disco-sig-param": "#24292e",
        "disco-sig-type": "#6f42c1",
        "disco-sig-default": "#005cc5",
        "disco-sig-operator": "#d73a49",
        "disco-sig-border": "#c7cdf5",
    },
    "dark_css_variables": {
        "color-brand-primary": "#8b95ff",
        "color-brand-content": "#a5adff",
        "color-api-background": "#1b1e33",
        "color-api-background-hover": "#232743",
        "color-api-name": "#a5adff",
        "color-api-pre-name": "#8b949e",
        "color-api-paren": "#8b949e",
        "color-inline-code-background": "#232743",
        "disco-sig-keyword": "#ff7b72",
        "disco-sig-param": "#e6edf3",
        "disco-sig-type": "#d2a8ff",
        "disco-sig-default": "#79c0ff",
        "disco-sig-operator": "#ff7b72",
        "disco-sig-border": "#3d4270",
    },
}
pygments_style = "github-light"
pygments_dark_style = "github-dark"
copybutton_prompt_text = r">>> |\.\.\. |\$ "
copybutton_prompt_is_regexp = True
exclude_patterns = ["_build"]
