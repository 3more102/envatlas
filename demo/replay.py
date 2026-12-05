"""Rebuild the bundled report on a temporary, synthetic Git project."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

root=Path(__file__).resolve().parent
if len(sys.argv)!=2:
    raise SystemExit("Usage: python demo/replay.py NEW_REPORT_DIRECTORY")
out=Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory() as temp:
    repo=Path(temp)/"fixture"
    shutil.copytree(root/"fixture",repo)
    subprocess.run(["git","-C",str(repo),"init","-q"],check=True)
    subprocess.run(["git","-C",str(repo),"add",".env.example","server.py","client.ts"],check=True)
    script=root.parent/"plugins/envatlas/skills/audit/scripts/audit.py"
    subprocess.run([sys.executable,str(script),str(repo),"--out",str(out)],check=True)
