"""Tests for sanitize_path_prefix and storage_path threading through upload_file.

Covers:
- sanitize_path_prefix acceptance and rejection rules (null byte, absolute path,
  disallowed characters, empty segments, whitespace normalization)
- generate_named_object_name / generate_unique_object_name prefix handling
- upload_file combining STORAGE_PATH_PREFIX env with per-call storage_path
"""

from __future__ import annotations

import io
import os
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

# Make the project root importable
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from upload_tools.utils import (
    generate_named_object_name,
    generate_unique_object_name,
    sanitize_path_prefix,
)


# ---------------------------------------------------------------------------
# sanitize_path_prefix
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw,expected",
    [
        (None, ""),
        ("", ""),
        ("   ", ""),
        ("job123", "job123/"),
        ("job123/task456", "job123/task456/"),
        ("job123/task456/", "job123/task456/"),
        ("JOB_123/Task-456", "JOB_123/Task-456/"),
        ("a/b/c/d/e", "a/b/c/d/e/"),
    ],
)
def test_accepts_valid_prefixes(raw, expected):
    assert sanitize_path_prefix(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "/",                          # bare absolute root
        "/absolute/path",            # leading /
        "..",                         # traversal alone
        "../escape",                  # relative traversal
        "foo/../bar",                 # traversal in the middle
        "foo/./bar",                  # dots disallowed entirely
        "with space",                 # whitespace disallowed
        "weird*chars",                # wildcard
        "semi;colon",                 # punctuation
        "uni\u00e9code",              # non-ASCII letter
        "foo//bar",                   # empty segment
        "null\x00byte",              # null byte
    ],
)
def test_rejects_invalid_prefixes(raw):
    with pytest.raises(ValueError):
        sanitize_path_prefix(raw)


def test_rejects_absolute_path_even_when_only_slash_prefix():
    """A bare ``/`` rstrips to empty, but ``/foo`` must fail explicitly."""
    with pytest.raises(ValueError):
        sanitize_path_prefix("/foo")


# ---------------------------------------------------------------------------
# Object name generators honor the prefix
# ---------------------------------------------------------------------------


def test_generate_unique_object_name_without_prefix():
    name = generate_unique_object_name("docx")
    assert name.endswith(".docx")
    assert "/" not in name


def test_generate_unique_object_name_with_prefix():
    prefix = sanitize_path_prefix("jobX/taskY")
    name = generate_unique_object_name("pptx", prefix=prefix)
    assert name.startswith("jobX/taskY/")
    assert name.endswith(".pptx")


def test_generate_named_object_name_without_prefix():
    name = generate_named_object_name("Quarterly Report", "xlsx")
    # <8-hex>_Quarterly_Report.xlsx
    assert name.endswith("_Quarterly_Report.xlsx")
    assert "/" not in name


def test_generate_named_object_name_with_prefix():
    prefix = sanitize_path_prefix("jobX/taskY")
    name = generate_named_object_name("My Doc", "docx", prefix=prefix)
    assert name.startswith("jobX/taskY/")
    assert name.endswith("_My_Doc.docx")


# ---------------------------------------------------------------------------
# upload_file integrates env prefix + per-call storage_path
# ---------------------------------------------------------------------------


def _reload_upload_tools_with_env(**env):
    """Reload config and upload_tools.main with a patched environment.

    Returns the freshly reloaded module so tests can invoke its public
    ``upload_file`` and inspect its generated object name.
    """
    import importlib
    import config as cfg_mod

    cfg_mod._CONFIG = None
    cfg_mod._LOGGING_CONFIGURED = True  # skip reconfiguring handlers

    # Ensure a valid strategy is set so Config.from_env() succeeds
    baseline = {"UPLOAD_STRATEGY": "LOCAL"}
    baseline.update(env)

    with patch.dict(os.environ, baseline, clear=True):
        import upload_tools.main as mod
        importlib.reload(mod)
        return mod


def test_upload_file_combines_env_and_call_prefix():
    """Env STORAGE_PATH_PREFIX + call storage_path should concatenate in order."""
    captured: dict = {}

    def fake_upload(file_object, object_name):
        captured["object_name"] = object_name
        return f"saved:{object_name}"

    mod = _reload_upload_tools_with_env(STORAGE_PATH_PREFIX="titan/")
    with patch.object(mod, "upload_to_local_folder", side_effect=fake_upload):
        result = mod.upload_file(io.BytesIO(b"hi"), "docx", filename="Hello", storage_path="job9/task1")

    assert result.startswith("saved:titan/job9/task1/")
    assert captured["object_name"].endswith("_Hello.docx")


def test_upload_file_env_only():
    captured: dict = {}

    def fake_upload(file_object, object_name):
        captured["object_name"] = object_name
        return "ok"

    mod = _reload_upload_tools_with_env(STORAGE_PATH_PREFIX="tenants/acme")
    with patch.object(mod, "upload_to_local_folder", side_effect=fake_upload):
        mod.upload_file(io.BytesIO(b"hi"), "xlsx")

    assert captured["object_name"].startswith("tenants/acme/")
    assert captured["object_name"].endswith(".xlsx")


def test_upload_file_call_only():
    captured: dict = {}

    def fake_upload(file_object, object_name):
        captured["object_name"] = object_name
        return "ok"

    mod = _reload_upload_tools_with_env()  # no env prefix
    with patch.object(mod, "upload_to_local_folder", side_effect=fake_upload):
        mod.upload_file(io.BytesIO(b"hi"), "xml", storage_path="job9/task1")

    assert captured["object_name"].startswith("job9/task1/")


def test_upload_file_neither_prefix_flat():
    captured: dict = {}

    def fake_upload(file_object, object_name):
        captured["object_name"] = object_name
        return "ok"

    mod = _reload_upload_tools_with_env()
    with patch.object(mod, "upload_to_local_folder", side_effect=fake_upload):
        mod.upload_file(io.BytesIO(b"hi"), "xml")

    assert "/" not in captured["object_name"]


def test_upload_file_rejects_invalid_storage_path():
    mod = _reload_upload_tools_with_env()
    with pytest.raises(RuntimeError, match="Error preparing upload"):
        mod.upload_file(io.BytesIO(b"hi"), "docx", storage_path="../escape")


def test_module_import_fails_on_invalid_env_prefix():
    """Invalid STORAGE_PATH_PREFIX should fail fast at import time."""
    with pytest.raises(RuntimeError, match="Invalid STORAGE_PATH_PREFIX"):
        _reload_upload_tools_with_env(STORAGE_PATH_PREFIX="/bad")
