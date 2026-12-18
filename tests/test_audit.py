from pathlib import Path
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
SCRIPT=ROOT/"plugins/envatlas/skills/audit/scripts/audit.py"
spec=importlib.util.spec_from_file_location("envatlas_audit",SCRIPT)
a=importlib.util.module_from_spec(spec)
spec.loader.exec_module(a)


class Audit(unittest.TestCase):
    def repo(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=Path(tmp.name)
        subprocess.run(["git","-C",str(root),"init","-q"],check=True)
        return root

    def test_python_aliases_ignores_comments_strings_and_writes(self):
        source='''import os as config
from os import environ as e, getenv as read
config.getenv("FOO")
e["BAR"]
read(key="ZED")
e[key]
e["WRITE_ONLY"] = ""
# config.getenv("NO")
text = 'config.getenv("NO2")'
'''
        hits,dyn=a.py_scan(source)
        self.assertEqual(set(hits),{("FOO",3),("BAR",4),("ZED",5)})
        self.assertEqual(dyn,[6])

    def test_binary_python_api_reports_literal_ascii_names_without_values(self):
        root = self.repo()
        (root/".env.example").write_text("KNOWN=fixture-value\n")
        (root/"bytes_config.py").write_text(
            'import os as config\n'
            'from os import environb as env, getenvb as read\n'
            'config.getenvb(b"KNOWN", b"fixture-default")\n'
            'read(key=b"REGION")\n'
            'env.get(b"MODE")\n'
            'config.environb[b"WORKERS"]\n'
            'env[key]\n'
            'env[b"NO\\xff"]\n'
            'env[b"WRITE_ONLY"] = b"fixture-write"\n'
            'read("THIS_IS_NOT_BYTES")\n'
            'config.getenv(b"NOT_A_TEXT_KEY")\n')
        subprocess.run(["git", "-C", str(root), "add", ".env.example", "bytes_config.py"], check=True)
        out = root/"audit-report"
        subprocess.run([sys.executable, str(SCRIPT), str(root), "--out", str(out)], check=True)
        output = (out/"audit.json").read_text()
        report = json.loads(output)
        self.assertEqual(report["documented_and_detected"], ["KNOWN"])
        self.assertEqual(report["missing_from_example"], ["MODE", "REGION", "WORKERS"])
        self.assertEqual(report["references"]["WORKERS"], [{"path": "bytes_config.py", "line": 6}])
        self.assertEqual([x["line"] for x in report["dynamic_locations"]], [7, 8, 10, 11])
        for forbidden in ("fixture-default", "fixture-value", "fixture-write", "WRITE_ONLY"):
            self.assertNotIn(forbidden, output)

    def test_js_dot_bracket_and_dynamic(self):
        src='''const a = process.env.WORKER_ID;
const b = process.env["STATIC"];
const c = process.env[name];
const unused = "process.env.FAKE";
// process.env.FAKE2
const str = `process.env.FAKE3`;
const pat = /process.env.FAKE4/;
obj.process.env.FAKE5;
'''
        hits,dyn=a.js_scan(src)
        self.assertEqual(hits,[("WORKER_ID",1),("STATIC",2)])
        self.assertEqual(dyn,[3])

    def test_main_comparison_never_reports_values_or_live_dotenv(self):
        root=self.repo()
        (root/".env.example").write_text("PORT=example-value-not-for-report\nOLD=\n")
        (root/".env").write_text("LIVE_TOKEN=must-not-surface\n")
        (root/".env.local.py").write_text('import os\nos.getenv("LIVE_OTHER")\n')
        (root/"server.py").write_text('import os\nos.getenv("PORT")\nos.getenv("REGION")\n')
        (root/"untracked.py").write_text('import os\nos.getenv("LOCAL_ONLY")\n')
        subprocess.run(["git","-C",str(root),"add",".env.example",".env",".env.local.py","server.py"],check=True)
        r=a.audit(root,None)
        self.assertEqual(r["missing_from_example"],["REGION"])
        self.assertEqual(r["documented_and_detected"],["PORT"])
        self.assertEqual(r["example_only"],["OLD"])
        for forbidden in ("LIVE_TOKEN","LIVE_OTHER","LOCAL_ONLY","example-value","must-not"):
            self.assertNotIn(forbidden,json.dumps(r))
        with self.assertRaisesRegex(ValueError,"Example must be"):
            a.audit(root,".env")

    def test_does_not_follow_source_symlinks(self):
        root=self.repo()
        (root/"not-source").write_text('import os\nos.getenv("OUTSIDE")\n')
        try:
            (root/"link.py").symlink_to(root/"not-source")
        except OSError:
            self.skipTest("Symlinks not available")
        subprocess.run(["git","-C",str(root),"add","link.py"],check=True)
        r=a.audit(root,None)
        self.assertEqual(r["skipped_files"],["link.py"])
        self.assertEqual(r["references"],{})

    def test_packaged_example_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            out=Path(temp)/"report"
            subprocess.run([sys.executable,str(ROOT/"demo/replay.py"),str(out)],check=True)
            report=json.loads((out/"audit.json").read_text())
            self.assertEqual(report["missing_from_example"],["PUBLIC_API_ENDPOINT","SERVICE_REGION"])
            self.assertEqual(report["documented_and_detected"],["APP_PORT"])
            self.assertEqual(report["example_only"],["LEGACY_MODE"])
            self.assertEqual(len(report["dynamic_locations"]),1)
            self.assertNotIn("8080",(out/"audit.md").read_text())
            self.assertEqual((out/"missing.env.example").read_text(),"PUBLIC_API_ENDPOINT=\nSERVICE_REGION=\n")


if __name__=="__main__":
    unittest.main()
