import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


RUNNER = Path(__file__).resolve().parents[1] / "skills" / "ai-wrapped" / "scripts" / "run.py"


class TestRunEntry(unittest.TestCase):
    def test_run_entry(self) -> None:
        env = os.environ.copy()
        env.pop("PYTHONPATH", None)
        with tempfile.TemporaryDirectory() as cwd:
            cases = (("--help", rb"--year\b"), ("--version", rb"^ai-wrapped \d\S*\s*$"))
            for flag, pattern in cases:
                with self.subTest(flag=flag):
                    output = subprocess.check_output([sys.executable, str(RUNNER), flag], cwd=cwd, env=env)
                    self.assertRegex(output, pattern)
