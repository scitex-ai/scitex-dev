"""What counts as passed, failed and not tested.

"Not tested" is a state of its own: never a pass and never a fault.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET

STATES = ("passed", "failed", "not tested", "could not run")
COUNTS = ("passed", "failed", "error", "not_tested", "expected_failure")


def judge_seam(counts, exit_code, has_results, timed_out=False, foreign_imports=False):
    """The state of one pytest run."""
    if timed_out:
        return "failed"
    if foreign_imports:  # the tests did not use the installed releases
        return "could not run"
    if counts["failed"] or counts["error"]:
        return "failed"
    if exit_code not in (0, 5) or not has_results:
        return "could not run"
    return "passed" if counts["passed"] else "not tested"


def why_not_tested(untested):
    """The different reasons of the untested tests in one line."""
    reasons = dict.fromkeys(u["reason"].strip().replace("\n", " ") for u in untested)
    return "; ".join(r or "no reason given" for r in reasons)[:500] or "no test ran"


def judge_run(seams):
    """Exit code and verdict of the whole run."""
    states = [s["state"] for s in seams]
    if "failed" in states:
        return 1, "failed"
    if "could not run" in states or not states:
        return 3, "could not run"
    if "not tested" in states or any(s.get("not_tested") for s in seams):
        return 0, "passed, with parts not tested"
    return 0, "passed"


def judge_guard(bad_exit, harmless_exit):
    """A guard must stop the bad call (exit 2) and let the harmless one pass (exit 0).

    The harmless call is needed because Python also ends with 2 when a file is missing.
    """
    if bad_exit != 2:
        return "failed", f"did not stop the bad call (exit {bad_exit}, expected 2)"
    if harmless_exit != 0:
        return "failed", f"also stops a harmless call (exit {harmless_exit})"
    return "passed", ""


def read_junit(junit, plan, modules, missing_module=lambda text: {}):
    """Counts, failures and untested tests from the results file of pytest.

    ``modules``: module name -> package. ``missing_module``: facts about a module that an
    installed package no longer has.
    """
    counts, failures, untested = dict.fromkeys(COUNTS, 0), [], []
    try:
        cases = list(ET.parse(junit).getroot().iter("testcase"))
    except (OSError, ET.ParseError):
        cases = []
    for case in cases:
        test = _test_name(case)
        problems = [x for x in case if x.tag in ("failure", "error")]
        skips = [x for x in case if x.tag == "skipped"]
        if problems:
            problem = problems[0]
            text = f"{problem.get('message') or ''}\n{problem.text or ''}"
            lines = _error_lines(problem, text)
            if re.search(plan["service_refused"], text, re.I):
                counts["not_tested"] += 1
                reason = " | ".join(lines)[:500]
                untested.append(
                    {"test": test, "kind": "service refused", "reason": reason}
                )
                continue
            state = "failed" if problem.tag == "failure" else "error"
            counts[state] += 1
            words = set(re.findall(r"\w+", " ".join(lines)))
            failures.append(
                {
                    "test": test,
                    "state": state,
                    "packages_named_in_error": sorted(
                        modules[w] for w in words if w in modules
                    ),
                    "lines": lines,
                    **missing_module(text),
                    "where": [
                        x.strip()[:300]
                        for x in (problem.text or "").splitlines()
                        if re.match(r"\S+:\d+: ", x)
                    ][-3:],
                }
            )
        elif skips:
            reason = skips[0].get("message") or ""
            if reason == "collection skipped":  # a whole file: the text has the reason
                reason = skips[0].text or reason
            if skips[0].get("type") == "pytest.xfail":
                counts["expected_failure"] += 1
                kind, gone = "expected failure (marked by the package)", {}
            else:
                counts["not_tested"] += 1
                gone = missing_module(reason)
                kind = (
                    "module gone from an installed package"
                    if gone
                    else _kind(reason, plan["not_tested"])
                )
            untested.append(
                {"test": test, "kind": kind, "reason": reason[:500], **gone}
            )
        else:
            counts["passed"] += 1
    return {"counts": counts, "failures": failures, "not_tested": untested}


def _kind(reason, rules):
    for rule in rules:
        if re.search(rule["pattern"], reason, re.I):
            return rule["kind"]
    return "other"


def _test_name(case):
    file, classname = case.get("file") or "", case.get("classname") or ""
    if not file:
        return "::".join(x for x in (classname, case.get("name")) if x)
    module = file[: -len(".py")] if file.endswith(".py") else file
    module = module.replace("/", ".")
    inner = classname[len(module) :] if classname.startswith(module) else classname
    inner = inner.strip(".").replace(".", "::")
    return "::".join(x for x in (file, inner, case.get("name")) if x)


def _error_lines(problem, text):
    marked = [
        x[1:].strip() for x in (problem.text or "").splitlines() if x.startswith("E ")
    ]
    return [x[:400] for x in (marked or text.splitlines()) if x.strip()][:14]
