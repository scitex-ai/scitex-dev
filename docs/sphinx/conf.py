#!/usr/bin/env python3
"""Sphinx configuration for scitex-dev documentation."""

project = "scitex-dev"
copyright = "2026, SciTeX contributors"
author = "SciTeX contributors"

extensions = [
    "sphinx.ext.autodoc",
    "sphinx.ext.napoleon",
    "sphinx.ext.viewcode",
    "sphinx.ext.intersphinx",
    "myst_parser",
    "sphinx_copybutton",
]

# Display source defaults instead of values resolved in the builder's HOME.
autodoc_preserve_defaults = True

templates_path = ["_templates"]
exclude_patterns = ["_build"]

html_theme = "sphinx_rtd_theme"
html_static_path = ["_static"]

intersphinx_mapping = {
    "python": ("https://docs.python.org/3", None),
}

myst_enable_extensions = [
    "colon_fence",
    "deflist",
]
