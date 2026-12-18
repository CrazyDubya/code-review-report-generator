import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

SOURCE = Path(os.environ.get("REPORT_SOURCE", str(Path(__file__).parent)))
sys.path.insert(0, str(SOURCE))

from code_analyzer import CodeAnalyzer  # noqa: E402


def run_cli(*args):
    return subprocess.run([sys.executable, str(SOURCE / "generate_review_report.py"), *map(str, args)],
                          capture_output=True, text=True, timeout=30)


class LanguageExtractorTests(unittest.TestCase):
    def analyze(self, name, text):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / name).write_text(text)
            return CodeAnalyzer(tmp).analyze_repository()

    def test_go(self):
        m = self.analyze("main.go", 'package main\n\nimport (\n\t"fmt"\n\tlog "github.com/x/log"\n)\n\n'
                         'type Server struct {}\ntype Handler interface {}\n\n'
                         'func main() {}\nfunc (s *Server) Run() error { return nil }\n')
        self.assertEqual(m['total_classes'], 2)
        self.assertEqual(m['total_functions'], 2)
        self.assertEqual(m['top_imports'], {'fmt': 1, 'github.com': 1})

    def test_rust(self):
        m = self.analyze("lib.rs", 'use std::io;\nuse crate::thing;\nextern crate serde;\n\n'
                         'pub struct A;\nenum B { X }\npub(crate) trait C {}\n\n'
                         'fn one() {}\npub async fn two() {}\n// TODO: tidy\n')
        self.assertEqual(m['total_classes'], 3)
        self.assertEqual(m['total_functions'], 2)
        self.assertEqual(m['top_imports'], {'serde': 1, 'std': 1})
        self.assertEqual(m['total_todos'], 1)

    def test_java(self):
        m = self.analyze("App.java", 'import java.util.List;\nimport static org.junit.Assert.assertTrue;\n\n'
                         'public class App {\n    public static void main(String[] args) {\n    }\n'
                         '    private int count(List<String> xs) {\n        return xs.size();\n    }\n}\n'
                         'interface Shape {}\n')
        self.assertEqual(m['total_classes'], 2)
        self.assertEqual(m['total_functions'], 2)
        self.assertEqual(m['top_imports'], {'java': 1, 'org': 1})


class TraversalTests(unittest.TestCase):
    def test_ties_sort_by_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("zeta.py", "alpha.py", "mid.py"):
                (Path(tmp) / name).write_text("x = 1\n")
            files = [f['path'] for f in CodeAnalyzer(tmp).analyze_repository()['largest_files']]
            self.assertEqual(files, ["alpha.py", "mid.py", "zeta.py"])

    def test_binary_and_oversized_files_are_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "bin.py").write_bytes(b"\x00\x01\x02")
            (Path(tmp) / "big.py").write_text("x = 1\n" * 400)
            (Path(tmp) / "ok.py").write_text("x = 1\n")
            m = CodeAnalyzer(tmp, max_file_kb=1).analyze_repository()
            self.assertEqual([f['path'] for f in m['largest_files']], ["ok.py"])
            reasons = {s['path']: s['reason'] for s in m['skipped_files']}
            self.assertEqual(reasons['bin.py'], 'binary')
            self.assertIn('1 KB', reasons['big.py'])

    def test_ignore_patterns(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "gen").mkdir()
            (root / "src").mkdir()
            (root / "gen" / "out.py").write_text("x = 1\n")
            (root / "src" / "keep.py").write_text("x = 1\n")
            (root / "src" / "skip_pb2.py").write_text("x = 1\n")
            m = CodeAnalyzer(tmp, ignore_patterns=["gen/", "*_pb2.py"]).analyze_repository()
            self.assertEqual([f['path'] for f in m['largest_files']], ["src/keep.py"])


class CliOptionTests(unittest.TestCase):
    def make_repo(self, tmp, lines=10):
        root = Path(tmp) / "repo"
        root.mkdir()
        (root / "main.py").write_text("def f():\n    pass\n" * (lines // 2))
        return root

    def test_json_format_and_compare(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.make_repo(tmp)
            base = Path(tmp) / "base.json"
            result = run_cli(root, "--format", "json", "-o", base)
            self.assertEqual(result.returncode, 0, result.stderr)
            data = json.loads(base.read_text())
            self.assertEqual(data['metrics']['code_files'], 1)
            (root / "extra.py").write_text("y = 2\n")
            report = Path(tmp) / "report.md"
            result = run_cli(root, "--compare", base, "-o", report)
            self.assertEqual(result.returncode, 0, result.stderr)
            text = report.read_text()
            self.assertIn("Changes Since Baseline", text)
            self.assertIn("Files added: 1.", text)

    def test_fail_on_critical_and_thresholds(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.make_repo(tmp, lines=40)
            out = Path(tmp) / "r.md"
            self.assertEqual(run_cli(root, "-o", out, "--fail-on-critical").returncode, 0)
            result = run_cli(root, "-o", out, "--fail-on-critical", "--warn-lines", "5", "--critical-lines", "20")
            self.assertEqual(result.returncode, 1)
            self.assertIn("over 20 lines", result.stderr)
            self.assertIn("🔴 > 20 lines", out.read_text())
            self.assertNotEqual(run_cli(root, "--warn-lines", "50", "--critical-lines", "10").returncode, 0)

    @unittest.skipUnless(shutil.which("git"), "git not installed")
    def test_git_diff(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.make_repo(tmp)
            git = lambda *a: subprocess.run(["git", "-C", str(root), *a], check=True, capture_output=True)
            git("init", "-q")
            git("-c", "user.email=t@example.com", "-c", "user.name=t", "add", ".")
            git("-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-qm", "base")
            (root / "new.py").write_text("def g():\n    pass\n")
            git("add", "new.py")
            out = Path(tmp) / "r.json"
            result = run_cli(root, "--git-diff", "HEAD", "--format", "json", "-o", out)
            self.assertEqual(result.returncode, 0, result.stderr)
            files = [f['path'] for f in json.loads(out.read_text())['metrics']['largest_files']]
            self.assertEqual(files, ["new.py"])
            bad = run_cli(root, "--git-diff", "no-such-ref", "-o", out)
            self.assertNotEqual(bad.returncode, 0)
            self.assertIn("base ref not found", bad.stderr)
            plain = Path(tmp) / "plain"
            plain.mkdir()
            self.assertIn("not one", run_cli(plain, "--git-diff", "HEAD", "-o", out).stderr)


if __name__ == "__main__":
    unittest.main()
