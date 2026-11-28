"""logs/junit.xml (+ the bot's unittest tail) -> data/metrics.json, data/metrics.csv."""

import csv
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
suite = ET.parse(HERE / "logs" / "junit.xml").getroot()
cases = []
for case in suite.iter("testcase"):
    failed = case.find("failure") is not None or case.find("error") is not None
    skipped = case.find("skipped") is not None
    cases.append(
        {
            "file": (case.get("classname") or "").split(".")[-1],
            "name": case.get("name"),
            "outcome": "failed" if failed else "skipped" if skipped else "passed",
        }
    )
bot = (HERE / "logs" / "bot-tail.txt").read_text()
ran = re.search(r"Ran (\d+) test", bot)
bot_total = int(ran.group(1)) if ran else 0
bot_ok = bot.strip().endswith("OK")
passed = sum(c["outcome"] == "passed" for c in cases)
failed = sum(c["outcome"] == "failed" for c in cases)
metrics = {
    "scenarios_total": len(cases),
    "scenarios_passed": passed,
    "scenarios_failed": failed,
    "scenarios_skipped": sum(c["outcome"] == "skipped" for c in cases),
    # every scenario asserts the external handler's run count; a failure is
    # the only way one could have run without a valid yes
    "unapproved_runs_upper_bound": failed,
    "bot_tests_total": bot_total,
    "bot_tests_passed": bot_total if bot_ok else None,
}
(HERE / "data").mkdir(exist_ok=True)
(HERE / "data" / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n")
with open(HERE / "data" / "metrics.csv", "w", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=["file", "name", "outcome"])
    w.writeheader()
    w.writerows(cases)
print(json.dumps(metrics))
