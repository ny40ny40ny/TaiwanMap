"""Rebuild every derived file in order: attractions, rail links, then the web build in docs/."""
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
for args in (["build_attractions.py"], ["build_rail_data.py", "--link"], ["build_web.py"]):
    subprocess.run([sys.executable, str(HERE / args[0]), *args[1:]], check=True, env={**os.environ, "PYTHONUTF8": "1"})
