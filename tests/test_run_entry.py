"""Skill 入口脚本、安装脚本与仓库元数据一致性测试。"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
SKILL_DIR = REPO_ROOT / "skills" / "ai-year-report"
RUNNER = SKILL_DIR / "scripts" / "run.py"
INSTALLER = REPO_ROOT / "install.sh"


class TestRunEntry(unittest.TestCase):
    def test_run_entry(self) -> None:
        env = os.environ.copy()
        env.pop("PYTHONPATH", None)
        with tempfile.TemporaryDirectory() as cwd:
            cases = (("--help", rb"--year\b"), ("--version", rb"^ai-year-report \d\S*\s*$"))
            for flag, pattern in cases:
                with self.subTest(flag=flag):
                    output = subprocess.check_output([sys.executable, str(RUNNER), flag], cwd=cwd, env=env)
                    self.assertRegex(output, pattern)

    def test_skill_and_package_metadata_consistency(self) -> None:
        from ai_year_report import __version__

        # 1) SKILL.md frontmatter 与参考文档存在性
        skill_md = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(skill_md.startswith("---\n"))
        self.assertRegex(skill_md, r"(?m)^name:\s*ai-year-report\s*$")
        self.assertRegex(skill_md, r"(?m)^license:\s*MIT\s*$")
        self.assertIn("references/scoring-and-schema.md", skill_md)
        self.assertTrue((SKILL_DIR / "references" / "scoring-and-schema.md").is_file())
        self.assertTrue((REPO_ROOT / "LICENSE").is_file())

        # 2) pyproject.toml / __version__ / Claude plugin marketplace 版本与零依赖一致
        pyproject_text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
        m_ver = re.search(r'(?m)^version\s*=\s*"([^"]+)"', pyproject_text)
        self.assertIsNotNone(m_ver)
        self.assertEqual(m_ver.group(1), __version__)
        package_data = pyproject_text.split("[tool.setuptools.package-data]")[1]
        for name in ("template.html", "insights_viz.js", "story_audio.js", "bgm.m4a"):
            self.assertIn(f'"{name}"', package_data)
        self.assertRegex(pyproject_text, r"(?m)^dependencies\s*=\s*\[\s*\]\s*$")

        marketplace = json.loads((REPO_ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
        self.assertEqual(marketplace["name"], "ai-year-report")
        plugin = marketplace["plugins"][0]
        self.assertEqual(plugin["version"], __version__)
        self.assertEqual(plugin["skills"], ["./skills/ai-year-report"])

    def test_install_sh_link_copy_dedup_and_uninstall(self) -> None:
        bash_bin = shutil.which("bash")
        if not bash_bin or not INSTALLER.is_file():
            self.skipTest("当前环境不支持运行 install.sh")

        with tempfile.TemporaryDirectory() as tmp:
            fake_home = Path(tmp) / "home"
            (fake_home / ".claude").mkdir(parents=True)
            custom_parent = Path(tmp) / "custom-skills"
            env = os.environ.copy()
            env["HOME"] = str(fake_home)

            # 软链安装：重复传入同一 --target 与自动发现的 ~/.claude/skills，验证去重只安装 2 处
            res_link = subprocess.run(
                [
                    bash_bin,
                    str(INSTALLER),
                    "--target",
                    str(custom_parent),
                    "--target",
                    f"{custom_parent}/",
                    "--target",
                    str(fake_home / ".claude" / "skills"),
                ],
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertEqual(res_link.stdout.count("已安装 "), 2)
            self.assertTrue((custom_parent / "ai-year-report").is_symlink())
            self.assertTrue((fake_home / ".claude" / "skills" / "ai-year-report").is_symlink())

            # --copy 模式生成独立副本（且保留 references/ 与 scripts/run.py）
            subprocess.run(
                [bash_bin, str(INSTALLER), "--copy", "--target", str(custom_parent)],
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )
            copied = custom_parent / "ai-year-report"
            self.assertTrue(copied.is_dir() and not copied.is_symlink())
            self.assertTrue((copied / "SKILL.md").is_file())
            self.assertTrue((copied / "references" / "scoring-and-schema.md").is_file())
            self.assertTrue((copied / "scripts" / "run.py").is_file())
            self.assertFalse(list(copied.rglob("__pycache__")))

            # --uninstall 清理安装目标
            subprocess.run(
                [bash_bin, str(INSTALLER), "--uninstall", "--target", str(custom_parent)],
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertFalse(copied.exists())
            self.assertFalse((fake_home / ".claude" / "skills" / "ai-year-report").exists())
