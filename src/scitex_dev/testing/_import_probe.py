"""Import each requested module and name; write one verdict per line.

Usage: ``python _import_probe.py REQUEST.json ANSWER.jsonl``. The request is
``{"imports": [["module", "name" or null], ...], "sisters": [root, ...]}``.
An answer line is ``[module, name, verdict, detail]`` with the verdict

- ``ok``: the import works;
- ``gone``: a module or name of an installed sister does not exist
  (``detail`` says which);
- ``unknown``: it cannot be said here (``detail`` says why). Another package
  is not installed, or the module is there and refuses to load.

Run in a process of its own, because it really imports: only that shows
modules a package makes at run time. It uses the standard library only.
"""

from __future__ import annotations

import importlib
import importlib.util
import json
import os
import sys
import warnings


def is_installed(root):
    """Whether ``root`` can be imported; an empty left-over folder cannot."""
    if root in sys.modules:
        return True
    try:
        spec = importlib.util.find_spec(root)
    except (ImportError, ValueError):
        return False
    if spec is None:
        return False
    if spec.origin is None:
        places = list(spec.submodule_search_locations or ())
        return any(
            name.endswith((".py", ".so", ".pyd"))
            for place in places
            for _, _, names in os.walk(place)
            for name in names
        )
    return True


def _one_line(error):
    text = " ".join(str(error).split())
    return f"{type(error).__name__}: {text}"[:200]


def _name_not_found(error):
    """``module:name`` of a failed ``from module import name``, else ``None``."""
    text = str(error)
    start = "cannot import name '"
    # A circular import gives the same text, and says so in it.
    if not text.startswith(start) or "partially initialized" in text:
        return None
    return f"{error.name}:{text[len(start) :].split(chr(39), 1)[0]}"


def judge(error, sisters):
    """``(verdict, detail)`` for an import that raised ``error``.

    A package may raise its own message ``from`` the first error, so the
    causes are looked at too.
    """
    seen = error
    while seen is not None:
        missing = getattr(seen, "name", None)
        if isinstance(seen, ImportError) and missing:
            root = missing.split(".", 1)[0]
            if not is_installed(root):
                return "unknown", f"{root} is not installed"
            if root in sisters:
                if isinstance(seen, ModuleNotFoundError):
                    return "gone", missing
                name = _name_not_found(seen)
                if name:
                    return "gone", name
        seen = seen.__cause__
    return "unknown", _one_line(error)


def probe(module, name, sisters):
    """``(verdict, detail)`` for ``import module`` or ``from module import name``."""
    root = module.split(".", 1)[0]
    if not is_installed(root):
        return "unknown", f"{root} is not installed"
    try:
        loaded = importlib.import_module(module)
        if name and not hasattr(loaded, name):
            importlib.import_module(f"{module}.{name}")
    except BaseException as e:  # a module may even call sys.exit
        return judge(e, sisters)
    return "ok", ""


def main(request_path, answer_path):
    # This file's own folder must not offer modules.
    here = os.path.dirname(os.path.abspath(__file__))
    sys.path[:] = [p for p in sys.path if os.path.abspath(p or ".") != here]
    warnings.simplefilter("ignore")
    with open(request_path, encoding="utf-8") as stream:
        request = json.load(stream)
    sisters = frozenset(request["sisters"])
    with open(answer_path, "w", encoding="utf-8") as answers:
        for module, name in request["imports"]:
            verdict, detail = probe(module, name, sisters)
            answers.write(json.dumps([module, name, verdict, detail]) + "\n")
            answers.flush()
    # A module imported here may have left a thread behind.
    os._exit(0)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])


# EOF
