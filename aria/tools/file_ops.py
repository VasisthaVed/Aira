import os

_ALLOWED_ROOT = os.path.abspath(os.getcwd())

def _safe_path(path: str) -> str:
    """Resolve path and reject anything that escapes the working directory."""
    resolved = os.path.abspath(path)
    if not resolved.startswith(_ALLOWED_ROOT):
        raise PermissionError(f"Path '{path}' is outside the project root.")
    return resolved

def write_file(path: str, content: str) -> str:
    """Writes content to a file. Path is relative to the project root."""
    try:
        safe = _safe_path(path)
        parent = os.path.dirname(safe)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(safe, "w", encoding="utf-8") as f:
            f.write(content)
        return f"Successfully wrote to {path}"
    except Exception as e:
        return f"Error writing file: {e}"

def read_file(path: str) -> str:
    """Reads a file and returns its content."""
    try:
        safe = _safe_path(path)
        with open(safe, "r", encoding="utf-8") as f:
            return f.read()
    except Exception as e:
        return f"Error reading file: {e}"
