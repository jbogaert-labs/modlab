#!/usr/bin/env python3
"""Print the results of one or more SARIF files as a readable list, for the job log and the run summary.

    .github/scripts/sarif-summary.py sarif-results/*.sarif

One line per result: level, rule, file:line and the first line of the message. Also appends a Markdown table to
$GITHUB_STEP_SUMMARY when that is set. Always exits 0: the scan job itself decides whether results fail the run.
"""
import json
import os
import sys
from collections import Counter


def rows(path):
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    for run in doc.get("runs", []):
        tool = run.get("tool", {}).get("driver", {}).get("name", "?")
        for r in run.get("results", []):
            loc = (r.get("locations") or [{}])[0].get("physicalLocation", {})
            uri = loc.get("artifactLocation", {}).get("uri", "?")
            line = loc.get("region", {}).get("startLine", "")
            msg = (r.get("message", {}).get("text") or "").strip().splitlines()
            yield tool, r.get("level", "warning"), r.get("ruleId", "?"), f"{uri}:{line}", (msg[0] if msg else "")[:160]


def main(paths):
    found = [row for p in paths if os.path.isfile(p) for row in rows(p)]
    found.sort(key=lambda x: ({"error": 0, "warning": 1, "note": 2}.get(x[1], 3), x[2], x[3]))
    print(f"{len(found)} result(s)")
    for tool, level, rule, where, msg in found:
        print(f"{level:7} {tool}: {rule}  {where}  {msg}")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            counts = Counter(level for _, level, *_ in found)
            f.write(f"### {', '.join(sorted({t for t, *_ in found})) or 'Scan'}: {len(found)} result(s) "
                    f"({', '.join(f'{n} {lv}' for lv, n in counts.most_common()) or 'none'})\n\n")
            if found:
                f.write("| Level | Rule | Location | Message |\n|---|---|---|---|\n")
                for _, level, rule, where, msg in found[:200]:
                    f.write(f"| {level} | `{rule}` | `{where}` | {msg.replace('|', '/')} |\n")
                f.write("\n")


if __name__ == "__main__":
    main(sys.argv[1:])
