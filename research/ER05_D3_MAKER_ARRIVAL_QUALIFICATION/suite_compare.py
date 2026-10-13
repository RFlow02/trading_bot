"""Compare negative outcomes of unittest runner logs by name, kind and full traceback text.

Usage: python -B -s -m research.ER05_D3_MAKER_ARRIVAL_QUALIFICATION.suite_compare <reference.log> <current.log> [<out.json>]
"""
import hashlib
import json
import re
import sys

SEPARATOR = "=" * 70
TOTAL = re.compile(r"^Ran (\d+) tests? in")
OUTCOME = re.compile(r"^(OK|FAILED)( \((.*)\))?$", re.M)


def parse(path):
    text = open(path, encoding="utf-8", errors="replace").read().replace("\r\n", "\n")
    negatives = {}
    for block in text.split(SEPARATOR + "\n")[1:]:
        head, _, body = block.partition("\n" + "-" * 70 + "\n")
        kind, _, name = head.partition(": ")
        if kind not in ("FAIL", "ERROR"):
            continue
        # The last block runs into the runner summary: keep the traceback only.
        body = body.split("\n" + "-" * 70 + "\nRan ")[0].rstrip("\n")
        negatives[name.strip()] = dict(kind=kind, traceback=body)
    ran = next((int(m.group(1)) for line in text.splitlines() if (m := TOTAL.match(line))), None)
    outcome = OUTCOME.findall(text)
    return dict(tests=ran, outcome=outcome[-1][0] + outcome[-1][1] if outcome else None, negatives=negatives,
                sha256=hashlib.sha256(text.encode("utf-8")).hexdigest())


def compare(reference, current):
    a, b = parse(reference), parse(current)
    names = sorted(set(a["negatives"]) | set(b["negatives"]))
    rows = {}
    for name in names:
        x, y = a["negatives"].get(name), b["negatives"].get(name)
        rows[name] = dict(in_reference=x is not None, in_current=y is not None,
                          kind_reference=None if x is None else x["kind"], kind_current=None if y is None else y["kind"],
                          full_traceback_identical=None if x is None or y is None else x["traceback"] == y["traceback"])
    return dict(reference=dict(path=reference, tests=a["tests"], outcome=a["outcome"], sha256=a["sha256"],
                               negatives=len(a["negatives"])),
                current=dict(path=current, tests=b["tests"], outcome=b["outcome"], sha256=b["sha256"],
                             negatives=len(b["negatives"])),
                new_negatives=[n for n, r in rows.items() if not r["in_reference"]],
                resolved_negatives=[n for n, r in rows.items() if not r["in_current"]],
                changed_tracebacks=[n for n, r in rows.items() if r["full_traceback_identical"] is False],
                rows=rows)


if __name__ == "__main__":
    result = compare(sys.argv[1], sys.argv[2])
    payload = json.dumps(result, indent=1, sort_keys=True) + "\n"
    if len(sys.argv) > 3:
        open(sys.argv[3], "w", encoding="utf-8", newline="\n").write(payload)
    print(json.dumps({k: result[k] for k in ("reference", "current", "new_negatives", "resolved_negatives",
                                             "changed_tracebacks")}, indent=1))
