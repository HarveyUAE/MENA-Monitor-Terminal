"""The situation service's image holds only what the Dockerfile copies, so a new import or data file can stop it starting."""
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_the_service_starts_from_the_files_the_image_holds(tmp_path):
    for sources, target in re.findall(r"^COPY (.+) (\S+)$", (ROOT / "Dockerfile").read_text(), re.M):
        (tmp_path / target).mkdir(exist_ok=True)
        for path in (p for pattern in sources.split() for p in ROOT.glob(pattern.rstrip("/"))):
            if path.is_dir():
                shutil.copytree(path, tmp_path / target, dirs_exist_ok=True, ignore=shutil.ignore_patterns("test_*", "__pycache__"))
            else:
                shutil.copy(path, tmp_path / target)
    run = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, 'scripts'); import situation_service"],
                         cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stderr[-800:]
