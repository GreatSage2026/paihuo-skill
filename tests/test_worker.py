"""用假的命令行程序检查 worker.py，不联网，不花额度。运行：python3 -m unittest discover tests"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

WORKER = Path(__file__).resolve().parent.parent / "paihuo" / "worker.py"
FAKE = """#!/bin/sh
env > .paihuo/env.txt
cat > /dev/null
out=.paihuo/ignored
while [ $# -gt 0 ]; do [ "$1" = -o ] && out=$2; shift; done
[ "$FAKE" = edit ] && echo x >> a.txt
[ "$FAKE" = fail ] && exit 3
echo done > $out
echo '{"result": "done"}'
"""


# 假的 ssh：把最后一个参数当命令在本机跑；远程目录里没有 .paihuo，先建一个给假程序用
FAKE_SSH = """#!/bin/sh
[ "$FAKE_SSH" = down ] && exit 255
for last; do :; done
eval "$(printf '%s' "$last" | sed 's/bash -lc/bash -c/; s/mkdir project out/mkdir -p project\\/.paihuo out/')"
"""


class WorkerTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.repo, self.home, programs = root / "repo", root / "home", root / "bin"
        for folder in (self.repo / ".paihuo", programs):
            folder.mkdir(parents=True)
        for name, text in (("codex", FAKE), ("claude", FAKE), ("ssh", FAKE_SSH)):
            (programs / name).write_text(text)
            (programs / name).chmod(0o755)
        clean = {key: value for key, value in os.environ.items() if not key.startswith("CODEX_")}
        self.env = {**clean, "PATH": f"{programs}:{os.environ['PATH']}", "PAIHUO_HOME": str(self.home)}
        (self.repo / "a.txt").write_text("a\n")
        (self.repo / ".paihuo" / "task.md").write_text("task\n")
        for command in (["init", "-q"], ["add", "a.txt"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "i"]):
            subprocess.run(["git", *command], cwd=self.repo, check=True)

    def call(self, *args, **env):
        done = subprocess.run([sys.executable, str(WORKER), *args], cwd=self.repo, env={**self.env, **env}, capture_output=True, text=True)
        return done.returncode, done.stdout

    def run_worker(self, name, *args, **env):
        return self.call("run", name, ".paihuo/task.md", "-d", "x", *args, **env)

    def add_deepseek(self):
        self.call("add", "deepseek")
        key = self.home / "deepseek.env"
        key.write_text("ANTHROPIC_AUTH_TOKEN=user-key\n")
        return key

    def test_other_providers_never_get_claude_login(self):
        self.add_deepseek()
        secrets = {"CLAUDE_CODE_OAUTH_TOKEN": "leak", "CLAUDE_CODE_MESSAGING_TOKEN": "leak", "CLAUDE_CODE_SDK_HAS_HOST_AUTH_REFRESH": "leak", "ANTHROPIC_API_KEY": "leak"}
        for name in ("deepseek", "codex"):
            self.run_worker(name, **secrets)
            seen = (self.repo / ".paihuo" / "env.txt").read_text()
            self.assertNotIn("leak", seen)
        self.run_worker("deepseek", **secrets)
        seen = (self.repo / ".paihuo" / "env.txt").read_text()
        self.assertIn("ANTHROPIC_AUTH_TOKEN=user-key", seen)
        self.assertIn("ANTHROPIC_BASE_URL=https://api.deepseek.com/anthropic", seen)
        self.assertIn(f"CLAUDE_CONFIG_DIR={self.home}", seen)

    def test_unrelated_secrets_are_not_passed_on(self):
        secrets = {name: "leak" for name in ("GITHUB_TOKEN", "AWS_SECRET_ACCESS_KEY", "AWS_ACCESS_KEY_ID", "PGPASSWORD",
                                             "GOOGLE_APPLICATION_CREDENTIALS", "GEMINI_API_KEY", "SSH_AUTH_SOCK")}
        secrets["DATABASE_URL"] = "postgres://me:leak@db/app"
        self.run_worker("codex", OPENAI_API_KEY="own-key", https_proxy="http://me:pw@proxy:1", MONKEY="fine", **secrets)
        seen = (self.repo / ".paihuo" / "env.txt").read_text()
        self.assertNotIn("leak", seen)
        for kept in ("OPENAI_API_KEY=own-key", "https_proxy=http://me:pw@proxy:1", "MONKEY=fine", "PATH="):
            self.assertIn(kept, seen)
        self.home.mkdir(exist_ok=True)
        (self.home / "workers.json").write_text(json.dumps({"codex": {"keep_env": ["GITHUB_TOKEN"]}}))
        self.run_worker("codex", GITHUB_TOKEN="allowed")
        self.assertIn("GITHUB_TOKEN=allowed", (self.repo / ".paihuo" / "env.txt").read_text())

    def test_codex_can_be_the_commander(self):
        # 申请到沙箱外运行以后，这个标记还在，不能拦；只在出错时提醒
        self.assertNotIn("沙箱外", self.run_worker("codex", CODEX_SANDBOX_NETWORK_DISABLED="1", FAKE="edit")[1])
        self.assertIn("沙箱外", self.run_worker("codex", CODEX_SANDBOX_NETWORK_DISABLED="1", FAKE="fail")[1])
        self.run_worker("codex", CODEX_THREAD_ID="mine", CODEX_HOME="/codex-home", CODEX_API_KEY="own-key")
        seen = (self.repo / ".paihuo" / "env.txt").read_text()
        self.assertNotIn("CODEX_THREAD_ID", seen)
        self.assertIn("CODEX_HOME=/codex-home", seen)
        self.assertIn("CODEX_API_KEY=own-key", seen)
        skill = self.repo / ".agents" / "skills" / "x"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("x\n")
        self.assertNotIn(".agents", self.run_worker("codex", FAKE="edit")[1])

    def test_presets_only_need_a_key(self):
        for name, url in (("kimi", "https://api.moonshot.cn/anthropic"), ("glm", "https://open.bigmodel.cn/api/anthropic")):
            self.assertIn("密钥还没填", self.call("add", name)[1])
            (self.home / f"{name}.env").write_text("ANTHROPIC_AUTH_TOKEN=user-key\n")
            self.run_worker(name)
            self.assertIn(f"ANTHROPIC_BASE_URL={url}", (self.repo / ".paihuo" / "env.txt").read_text())

    def test_key_file_must_be_private_and_filled(self):
        self.call("add", "deepseek")
        self.assertIn("密钥还没填", self.run_worker("deepseek")[1])
        self.assertEqual((self.home / "deepseek.env").stat().st_mode & 0o077, 0)
        self.add_deepseek().chmod(0o644)
        self.assertIn("chmod 600", self.run_worker("deepseek")[1])

    def test_results_are_reported_honestly(self):
        self.assertIn("一个文件都没改", self.run_worker("codex", "-t", "true")[1])
        self.assertIn("测试通过", self.run_worker("codex", "-t", "true", FAKE="edit")[1])
        self.assertIn("测试没过", self.run_worker("codex", "-t", "false", FAKE="edit")[1])
        self.assertIn("却动了文件", self.run_worker("codex", "-m", "explore", FAKE="edit")[1])
        code, text = self.run_worker("codex", FAKE="fail")
        self.assertEqual(code, 1)
        self.assertIn("没跑完", text)
        self.assertEqual(len(self.call("log")[1].splitlines()), 5)

    def test_remote_worker_brings_back_only_its_changes(self):
        (self.repo / ".gitignore").write_text(".env\n")
        (self.repo / ".env").write_text("SECRET=1\n")
        (self.repo / "未提交.txt").write_text("新\n")
        self.assertIn("可以用了", self.call("remote", "codex", "box")[1])
        spy = self.repo.parent / "bin" / "codex"
        spy.write_text(FAKE.replace("env > .paihuo/env.txt", f"ls -A > {self.repo.parent}/seen.txt; rm 未提交.txt; printf 'b\\n' > 新文件.txt"))
        code, text = self.run_worker("codex", "-t", "grep -q x a.txt", FAKE="edit")
        self.assertEqual(code, 0, text)
        self.assertIn("在 box 上", text)
        self.assertIn("测试通过", text)
        self.assertEqual((self.repo / "a.txt").read_text(), "a\nx\n")
        self.assertEqual((self.repo / "新文件.txt").read_text(), "b\n")
        self.assertFalse((self.repo / "未提交.txt").exists())
        seen = (self.repo.parent / "seen.txt").read_text().split()
        self.assertIn("a.txt", seen)
        self.assertNotIn(".env", seen)

    def test_remote_conflict_and_lost_connection_are_reported(self):
        self.call("remote", "codex", "box")
        self.assertIn("连不上 box", self.run_worker("codex", FAKE_SSH="down")[1])
        spy = self.repo.parent / "bin" / "codex"
        spy.write_text(FAKE + f"echo mine > {self.repo}/a.txt\n")
        code, text = self.run_worker("codex", FAKE="edit")
        self.assertEqual(code, 1)
        self.assertIn("没能合回本机", text)
        self.assertEqual((self.repo / "a.txt").read_text(), "mine\n")
        self.add_deepseek()
        self.assertIn("只能在本机跑", self.call("remote", "deepseek", "box")[1])


if __name__ == "__main__":
    unittest.main()
