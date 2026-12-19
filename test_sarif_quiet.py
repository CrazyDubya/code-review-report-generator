import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SOURCE = Path(os.environ.get("REPORT_SOURCE", str(Path(__file__).parent)))


def run_cli(*args):
    return subprocess.run([sys.executable, str(SOURCE / "generate_review_report.py"), *map(str, args)],
                          capture_output=True, text=True, timeout=30)


class SarifAndQuietTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name) / "repo"
        (self.repo / "pkg").mkdir(parents=True)
        (self.repo / "pkg" / "big.py").write_text("x = 1\n" * 30)
        (self.repo / "pkg" / "huge.py").write_text("y = 2\n" * 60)
        (self.repo / "small.py").write_text("# TODO: one\n# FIXME: two\nz = 3\n")

    def tearDown(self):
        self.tmp.cleanup()

    def test_sarif_lists_size_and_marker_findings(self):
        out = Path(self.tmp.name) / "report.sarif"
        result = run_cli(self.repo, "--format", "sarif", "-o", out,
                         "--warn-lines", "20", "--critical-lines", "50", "--no-gitignore")
        self.assertEqual(result.returncode, 0, result.stderr)
        log = json.loads(out.read_text())
        self.assertEqual(log["version"], "2.1.0")
        run = log["runs"][0]
        rule_ids = {r["id"] for r in run["tool"]["driver"]["rules"]}
        found = sorted((r["ruleId"], r["level"], r["locations"][0]["physicalLocation"]["artifactLocation"]["uri"])
                       for r in run["results"])
        self.assertEqual(found, [
            ("CRR001", "error", "pkg/huge.py"),
            ("CRR002", "warning", "pkg/big.py"),
            ("CRR003", "note", "small.py"),
        ])
        self.assertTrue({r[0] for r in found} <= rule_ids)

    def test_sarif_default_output_name(self):
        result = subprocess.run([sys.executable, str(SOURCE / "generate_review_report.py"), str(self.repo),
                                 "--format", "sarif", "--no-gitignore"],
                                capture_output=True, text=True, timeout=30, cwd=self.tmp.name)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((Path(self.tmp.name) / "CODE_REVIEW_REPORT.sarif").exists())

    def test_quiet_prints_one_line_and_keeps_exit_code(self):
        out = Path(self.tmp.name) / "r.md"
        result = run_cli(self.repo, "-q", "-o", out, "--warn-lines", "20", "--critical-lines", "50",
                         "--no-gitignore", "--fail-on-critical")
        self.assertEqual(result.returncode, 1)
        lines = result.stdout.strip().splitlines()
        self.assertEqual(lines, ["files=3 lines=96 warnings=1 critical=1 todos=1 fixmes=1"])
        self.assertTrue(out.exists())


if __name__ == "__main__":
    unittest.main()
