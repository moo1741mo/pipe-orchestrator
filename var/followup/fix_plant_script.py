from pathlib import Path

p = Path('/tmp/work/pipe-orchestrator/var/followup/resume_plants.py')
s = p.read_text()
s = s.replace("""import hashlib
import subprocess
import sys
from pathlib import Path""", """import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path""")
s = s.replace("""    BAT.write_text(text)
    run = subprocess.run([sys.executable, "-m", "pytest", test, "-q"], cwd=ROOT,
                         capture_output=True, text=True)""",
"""    BAT.write_text(text)
    # the plants differ in content but not always in size, and a bytecode cache keyed by (mtime,
    # size) can then hand pytest the previous plant: clear it and write none, so every plant is
    # measured as it stands
    shutil.rmtree(ROOT / "scripts" / "__pycache__", ignore_errors=True)
    environment = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    run = subprocess.run([sys.executable, "-m", "pytest", test, "-q"], cwd=ROOT,
                         capture_output=True, text=True, env=environment)""")
p.write_text(s)
print("plant script fixed")
