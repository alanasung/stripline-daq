import subprocess
import sys

from stripline.drive import ROOT


def test_readme_tables_come_from_the_committed_results():
    p = subprocess.run([sys.executable, "-m", "stripline.readme", "--check"], cwd=ROOT, capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
