import re
import uuid


# Whitelist for storage path prefixes. Dots are deliberately excluded so that
# traversal sequences like ``..`` cannot appear, and so that suffix-sniffing in
# ``get_content_type`` cannot be fooled by a path component that contains a
# document extension.
_PATH_PREFIX_RE = re.compile(r"[A-Za-z0-9_/-]+")


def sanitize_path_prefix(prefix: str | None) -> str:
    """Validate and normalize a storage path prefix.

    The returned value is safe to prepend to a generated object name. An empty
    string is returned when no prefix was supplied. When a prefix is supplied,
    the return value always ends with exactly one ``/`` so callers can do
    ``f"{prefix}{object_name}"`` without worrying about separators.

    :param prefix: Raw prefix from config or MCP caller. May be None or empty.
    :return: Normalized prefix, either ``""`` or ``"<safe>/"``.
    :raises ValueError: If the prefix contains a null byte, is absolute,
        contains characters outside ``[A-Za-z0-9_/-]``, or has empty segments.
    """
    if prefix is None:
        return ""
    if "\x00" in prefix:
        raise ValueError("Invalid storage path: null bytes are not allowed")

    normalized = prefix.strip()
    if not normalized:
        return ""
    if normalized.startswith("/"):
        raise ValueError(
            "Invalid storage path: absolute paths are not allowed (remove leading '/')"
        )

    normalized = normalized.rstrip("/")
    if not normalized:
        return ""

    if not _PATH_PREFIX_RE.fullmatch(normalized):
        raise ValueError(
            "Invalid storage path: only [A-Za-z0-9_/-] characters are allowed"
        )
    if "//" in normalized:
        raise ValueError("Invalid storage path: empty segments are not allowed")

    return normalized + "/"


def generate_unique_object_name(suffix: str, prefix: str = "") -> str:
    """Generate a unique object name using UUID and preserve the file extension.

    :param suffix: File extension (e.g., 'pptx').
    :param prefix: Pre-sanitized path prefix including trailing ``/``. Defaults
        to empty (flat bucket root).
    """
    unique_id = str(uuid.uuid4())
    return f"{prefix}{unique_id}.{suffix}"


def sanitize_filename(name: str) -> str:
    """Sanitize a human-readable name into a safe filename component.

    Strips unsafe characters, replaces whitespace with underscores, and truncates
    to a reasonable length.

    :param name: Raw filename or title string
    :return: Sanitized string safe for use in object/blob names
    """
    # Remove characters that are unsafe for filenames/URLs
    name = re.sub(r'[^\w\s\-.]', '', name)
    # Collapse whitespace to single underscores
    name = re.sub(r'\s+', '_', name.strip())
    # Truncate to 100 chars to avoid overly long names
    name = name[:100]
    return name or "document"


def generate_named_object_name(filename: str, suffix: str, prefix: str = "") -> str:
    """Generate an object name using a human-readable filename with a short UUID prefix.

    :param filename: Human-readable filename (will be sanitized)
    :param suffix: File extension (e.g., 'pptx', 'docx', 'xlsx', 'eml')
    :param prefix: Pre-sanitized path prefix including trailing ``/``. Defaults
        to empty (flat bucket root).
    :return: Object name like '<prefix>a1b2c3d4_My_Report.docx'
    """
    safe_name = sanitize_filename(filename)
    short_id = uuid.uuid4().hex[:8]
    return f"{prefix}{short_id}_{safe_name}.{suffix}"


def get_content_type(file_name: str) -> str:
    """Determine content type based on file extension.

    :param file_name: Name of the file
    :return: MIME type string
    :raises ValueError: If file type is unknown
    """
    if "pptx" in file_name:
        return "application/vnd.openxmlformats-officedocument.presentationml.presentation"
    elif "docx" in file_name:
        return "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    elif "xlsx" in file_name:
        return "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    elif "eml" in file_name:
        return "application/octet-stream"
    elif "xml" in file_name:
        return "application/xml"
    else:
        raise ValueError("Unknown file type")
