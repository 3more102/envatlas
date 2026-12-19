import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "plugins/envatlas/skills/audit/scripts/audit.py"


class JSAssignmentCLI(unittest.TestCase):
    def report(self, extension, source):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            (root / ".env.example").write_text("DOCUMENTED=\n", encoding="utf-8")
            app = root / ("app" + extension)
            app.write_text(source, encoding="utf-8")
            subprocess.run(["git", "add", ".env.example", app.name], cwd=root, check=True)
            out = root / "result"
            subprocess.run([sys.executable, str(SCRIPT), str(root), "--out", str(out)],
                           check=True, capture_output=True, text=True)
            return (json.loads((out / "audit.json").read_text()),
                    (out / "missing.env.example").read_text())

    def test_plain_js_and_ts_assignments_do_not_generate_placeholders(self):
        for suffix in (".js", ".ts"):
            with self.subTest(suffix=suffix):
                report, missing = self.report(
                    suffix,
                    'process.env.INITIALIZED = "default";\n'
                    'process.env["LOCAL"] /* setup */ = "local";\n'
                    'console.log(process.env.DOCUMENTED);\n',
                )
                self.assertEqual(report["missing_from_example"], [])
                self.assertEqual(report["documented_and_detected"], ["DOCUMENTED"])
                self.assertEqual(missing, "")

    def test_equality_compound_assignment_and_rhs_remain_reads(self):
        report, missing = self.report(
            ".js",
            'const a = process.env.LOOSE == "yes";\n'
            'const b = process.env["STRICT"] === "yes";\n'
            'process.env.COMPOUND += "suffix";\n'
            'process.env["NULLISH"] ??= "default";\n'
            'process.env.RHS = process.env.RHS || "default";\n',
        )
        keys = ["COMPOUND", "LOOSE", "NULLISH", "RHS", "STRICT"]
        self.assertEqual(report["missing_from_example"], keys)
        self.assertEqual(report["references"]["RHS"], [{"path": "app.js", "line": 5}])
        self.assertEqual(missing, "".join(key + "=\n" for key in keys))
