"""Safe, explicit loading of opt-in local extensions."""
import importlib
import re

_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,47}$")
_ALLOWED_KINDS = {"screens", "sensors", "modules"}


def load_extension(kind, name):
    """Load one package-local extension by name; never scan/import directories."""
    if kind not in _ALLOWED_KINDS or not isinstance(name, str) or not _NAME_RE.fullmatch(name):
        raise ValueError("Invalid extension name or type")
    return importlib.import_module(f"zegar_app.extensions.{kind}.{name}")

def load_fresh_module(name, source_path, source):
    """Load one explicitly registered local module from exact source bytes.
    No import cache or directory scanning; legacy extension loader unchanged.
    """
    import hashlib
    import sys
    import types
    from pathlib import Path
    if not isinstance(name, str) or not _NAME_RE.fullmatch(name):
        raise ValueError("Invalid extension name")
    expected = Path(__file__).resolve().parents[1] / "extensions" / "modules" / (name + ".py")
    if Path(source_path).resolve() != expected or expected.is_symlink():
        raise ValueError("Invalid extension path")
    digest = hashlib.sha256(source).hexdigest()
    import uuid
    key = f"zegar_app.extensions.modules._hot_{name}_{digest}_{uuid.uuid4().hex}"
    module = types.ModuleType(key)
    module.__file__ = str(expected)
    module.__package__ = "zegar_app.extensions.modules"
    previous = sys.modules.get(key)
    sys.modules[key] = module
    try:
        exec(compile(source, str(expected), "exec"), module.__dict__)
    except BaseException:
        if previous is None:
            sys.modules.pop(key, None)
        else:
            sys.modules[key] = previous
        raise
    return module
