"""JSON stdin bridge for Claude and Hermes shell hooks."""

import argparse
import contextlib
import json
import sys

import scitex_logging as slogging

from ._dispatch import dispatch
from ._notices import take_notices


def notices_for_client(payload, notices):
    """The stdout of a hook that lets the call pass, or ``""``.

    Claude never sees the stderr of a hook that exits with 0. It reads these
    two fields (https://code.claude.com/docs/en/hooks): ``additionalContext``
    is for the model, ``systemMessage`` for the user. No permission decision is
    given, because "allow" would skip the user's own permission prompt. Hermes
    has no such field for ``pre_tool_call``, so its stdout stays empty.
    """
    if not notices or payload.get("hook_event_name") != "PreToolUse":
        return ""
    text = "\n".join(notices)
    return json.dumps(
        {
            "systemMessage": text,
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "additionalContext": text,
            },
        }
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", required=True)
    args = parser.parse_args()
    payload = {}
    try:
        payload = json.load(sys.stdin)
        # Clients parse stdout: a package that prints on import must not break it.
        with contextlib.redirect_stdout(sys.stderr):
            findings = dispatch(payload, provider=args.provider)
    except (ValueError, OSError, TypeError) as exc:
        findings = [f"Cannot verify hook payload ({type(exc).__name__})"]
    for finding in findings:
        slogging.getLogger(__name__).error(finding)
    if findings:
        return 2
    sys.stdout.write(notices_for_client(payload, take_notices()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
