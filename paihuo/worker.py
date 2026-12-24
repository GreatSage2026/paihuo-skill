#!/usr/bin/env python3
"""派活的脚本。只用标准库。总指挥可以是 Claude Code、Codex，或别的能读 Skill、能跑命令的 Agent。

worker.py list                          能派给谁、各自擅长什么
worker.py run <工人> <任务文件> -d 在干什么 -w 为什么派给它 [-m explore|write] [-e 档位] [-t 测试命令]
worker.py add deepseek|kimi|glm         接入 DeepSeek、Kimi、智谱（密钥由用户自己填进文件）
worker.py add <名字> --kind claude --url 接口地址 --model 模型 --good-at 擅长什么
worker.py add <名字> --kind command --command "命令" --good-at 擅长什么
worker.py remote <工人> <ssh 名字|off>    让这个工人在远程服务器上干活，off 改回本机
worker.py log                           看派活日志
"""
import argparse
import hashlib
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOME = Path(os.environ.get("PAIHUO_HOME", Path.home() / ".config" / "paihuo"))
EFFORTS = ["low", "medium", "high", "xhigh", "max"]
SSH = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-o", "ServerAliveInterval=30"]
MARK = b"\n==paihuo-result==\n"
# 名字像密钥的环境变量不带给工人，只留它自己登录要用的；还想留别的，在 workers.json 里写 keep_env
SECRET = re.compile(r"TOKEN|SECRET|PASSW|CREDENTIAL|APIKEY|(^|_)KEY(_|$)|(^|_)(PAT|COOKIE)$|^SSH_AUTH_SOCK$", re.I)
SECRET_URL = re.compile(r"://[^/\s@]*:[^/\s@]+@")
OWN_KEYS = {"codex": ["OPENAI_API_KEY", "CODEX_API_KEY"], "agy": ["GEMINI_API_KEY", "GOOGLE_API_KEY"]}
PROGRAMS = {"codex": "codex", "agy": "agy", "claude": "claude"}
PRESETS = {
    "deepseek": {
        "label": "DeepSeek", "kind": "claude", "model": "deepseek-flash[1m]", "url": "https://api.deepseek.com/anthropic",
        "good_at": "量大、规则清楚、容易检查的活：批量改名、补注释和测试、整理数据、翻译文案，按量付费很便宜",
        "watch_out": "设计没写清楚的活和难查的 bug 先别给它",
    },
    "kimi": {
        "label": "Kimi", "kind": "claude", "model": "kimi-k3[1m]", "url": "https://api.moonshot.cn/anthropic",
        "good_at": "照着写好的设计做具体的活：加接口、写页面、补测试",
        "watch_out": "没有实测过，先从小活开始派",
    },
    "glm": {
        "label": "智谱 GLM", "kind": "claude", "model": "glm-5.4[1m]", "url": "https://open.bigmodel.cn/api/anthropic",
        "good_at": "照着写好的设计做具体的活：加接口、写页面、补测试",
        "watch_out": "没有实测过，先从小活开始派",
    },
}
# 总指挥自己的设置和 Skill 所在的目录，不算项目改动，也不上传
NOT_PROJECT = [":!.claude", ":!.agents", ":!.codex"]
RULES = {
    "write": "按任务单里的设计做，不要另想一套方案。设计走不通，或者缺了要紧的决定，就停下来，在汇报里写明卡在哪，不要自己猜。"
             "只改当前目录里的文件，不要提交 git，不要动 .paihuo、.claude、.agents 和 .codex，不要再派给别的 AI。做完自己跑测试。"
             "最后用不超过 8 行汇报：做了什么、测试结果、没做完或拿不准的地方、哪里跟设计不一样。",
    "explore": "这次只看不改，不要新建、修改或删除任何文件，也不要再派给别的 AI。"
               "最后用不超过 25 行汇报：结论、相关文件和行号、要注意的坑。每条标明是「查过」还是「推测」。",
}


def fail(message):
    print(message)
    sys.exit(2)


def load_workers():
    workers = json.loads((HERE / "workers.json").read_text(encoding="utf-8"))
    mine = HOME / "workers.json"
    if mine.exists():
        for name, item in json.loads(mine.read_text(encoding="utf-8")).items():
            workers[name] = {**workers.get(name, {}), **item}
    return workers


def program(worker):
    if worker["kind"] == "command":
        return shlex.split(worker["command"])[0]
    return PROGRAMS[worker["kind"]]


def read_env(path):
    values = {}
    for line in Path(path).expanduser().read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip().strip("'\"")
    return values


def problem(worker):
    """用不了就返回原因，能用返回空字符串。"""
    if worker.get("off"):
        return "已停用"
    if worker.get("host"):
        if worker["kind"] == "claude" or worker.get("env_file"):
            return "要用密钥的模型只能在本机跑，密钥不往服务器上传"
        check = (f"for c in git tar {shlex.quote(program(worker))}; do command -v $c >/dev/null || exit 1; done; "
                 "cat /proc/sys/kernel/apparmor_restrict_unprivileged_userns 2>/dev/null || true")
        done = subprocess.run([*SSH, worker["host"], f"bash -lc {shlex.quote(check)}"], stdin=subprocess.DEVNULL, capture_output=True)
        if done.returncode == 255:
            return f"连不上 {worker['host']}，先确认 ssh {worker['host']} 不用输密码就能登录"
        if done.returncode:
            return f"{worker['host']} 上没找到 {program(worker)}、git 或 tar"
        if worker["kind"] == "agy" and done.stdout.split()[-1:] == [b"1"]:
            return f"{worker['host']} 的系统设置不让 Antigravity 开沙箱（Ubuntu 24 默认这样），它读不了文件，先让它留在本机"
        return ""
    if not shutil.which(program(worker)):
        return f"没找到 {program(worker)} 命令，先安装并登录"
    if worker.get("env_file"):
        path = Path(worker["env_file"]).expanduser()
        if not path.exists():
            return f"缺少密钥文件 {path}"
        if os.name == "posix" and path.stat().st_mode & 0o077:
            return f"密钥文件别人也能读，先运行 chmod 600 {path}"
        if not read_env(path).get(worker.get("key_name", "ANTHROPIC_AUTH_TOKEN")):
            return f"密钥还没填，打开 {path} 填好再用"
    return ""


def git(*args):
    return subprocess.run(["git", *args], capture_output=True).stdout


def snapshot():
    digest = hashlib.sha256(git("diff", "HEAD", "--", ".", *NOT_PROJECT))
    for name in git("ls-files", "-o", "--exclude-standard", "-z", "--", ".", *NOT_PROJECT).split(b"\0"):
        path = Path(os.fsdecode(name))
        if name and path.is_file():
            digest.update(name + path.read_bytes())
    return digest.hexdigest()


def clean_env(worker):
    """Claude 的变量只给用 Claude 自己登录的工人；其他像密钥的变量谁也不给，免得被带出去。"""
    own_claude = worker["kind"] == "claude" and not worker.get("url")
    keep = OWN_KEYS.get(worker["kind"], []) + worker.get("keep_env", [])
    if worker.get("host"):
        keep = keep + ["SSH_AUTH_SOCK"]  # 只给本机的 ssh 登录用，不会传到服务器
    env = {}
    for key, value in os.environ.items():
        if key.startswith(("CLAUDE", "ANTHROPIC")):
            passed = own_claude and key != "CLAUDECODE"
        elif key.startswith("CODEX_") and key != "CODEX_HOME":
            passed = key in keep  # 总指挥是 Codex 时，它这次会话的编号和沙箱标记不传给工人
        else:
            secret = SECRET.search(key) or (SECRET_URL.search(value) and not key.lower().endswith("_proxy"))
            passed = key in keep or not secret
        if passed:
            env[key] = value
    return env


def build(worker, mode, effort, prompt, report):
    """返回 (命令, 从标准输入给的内容, 额外环境变量)。"""
    kind, model = worker["kind"], worker.get("model")
    if kind == "codex":
        sandbox = "read-only" if mode == "explore" else "workspace-write"
        command = ["codex", "exec", "--json", "-o", str(report), "-s", sandbox, "--skip-git-repo-check"]
        command += ["-m", model] if model else []
        return command + ["-c", f"model_reasoning_effort={effort}", "-"], prompt, {}
    if kind == "agy":
        # 无人值守时外部工具（MCP）会被拒绝，而且整次任务直接中断
        prompt += "只用自带的读文件、搜索和命令行工具，不要调用任何 MCP 工具，否则任务会中断。\n"
        # Antigravity 的档位写在模型名里，最高到 xhigh
        name = f"{model}-{'xhigh' if effort == 'max' else effort}"
        return ["agy", "-p", prompt, "--model", name, "--mode", "auto", "--sandbox", "--output-format", "json"], None, {}
    if kind == "claude":
        settings = {"sandbox": {"enabled": True, "autoAllowBashIfSandboxed": mode == "write", "allowUnsandboxedCommands": False}}
        command = ["claude", "-p", "--output-format", "json", "--effort", effort, "--setting-sources", "project",
                   "--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence",
                   "--settings", json.dumps(settings)]
        command += ["--model", model] if model else []
        command += ["--tools", "Read,Grep,Glob"] if mode == "explore" else ["--permission-mode", "acceptEdits"]
        extra = read_env(worker["env_file"]) if worker.get("env_file") else {}
        if worker.get("url"):
            extra["ANTHROPIC_BASE_URL"] = worker["url"]
            extra["CLAUDE_CONFIG_DIR"] = str(HOME / "claude-config")  # 读不到本机 Claude 的登录和设置
            for slot in ("OPUS", "SONNET", "HAIKU", "FABLE"):
                extra[f"ANTHROPIC_DEFAULT_{slot}_MODEL"] = model
            extra["CLAUDE_CODE_SUBAGENT_MODEL"] = model
        return command, prompt, extra
    extra = read_env(worker["env_file"]) if worker.get("env_file") else {}
    return [part.replace("{effort}", effort) for part in shlex.split(worker["command"])], prompt, extra


def run_remote(host, command, stdin, raw, errors, report, patch):
    """把项目打包传到服务器的临时目录，跑完只带回汇报和改动。被 git 忽略的文件不上传。"""
    script = f"""cd project || exit 1
git init -q . && git add -Af . && git -c user.name=paihuo -c user.email=paihuo@localhost commit -qm start --allow-empty --no-verify || exit 1
{shlex.join(command)} < ../stdin > ../out/raw 2> ../out/err
echo $? > ../out/code
git add -A . && git diff --cached --binary HEAD -- . ':!.paihuo' {shlex.join(NOT_PROJECT)} > ../out/patch
"""
    pack = io.BytesIO()
    with tarfile.open(fileobj=pack, mode="w:gz") as tar:
        for name, text in (("run.sh", script), ("stdin", stdin or "")):
            info = tarfile.TarInfo(name)
            info.size = len(text.encode())
            tar.addfile(info, io.BytesIO(text.encode()))
        for name in sorted(set(git("ls-files", "-co", "--exclude-standard", "-z", "--", ".", *NOT_PROJECT).split(b"\0"))):
            path = os.fsdecode(name)
            if name and (os.path.islink(path) or os.path.isfile(path)):
                tar.add(path, "project/" + path, recursive=False)
    steps = ('d=$(mktemp -d) && trap \'rm -rf "$d"\' EXIT && cd "$d" && mkdir project out && tar xzf - && '
             f'bash run.sh >&2 && printf {shlex.quote(MARK.decode())} && tar czf - out')
    done = subprocess.run([*SSH, host, f"bash -lc {shlex.quote(steps)}"], input=pack.getvalue(), capture_output=True)
    _, found, data = done.stdout.partition(MARK)
    if not found:
        errors.write_bytes(done.stderr)
        raw.write_bytes(b"")
        return done.returncode or 1
    code = 1
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        for name, target in (("raw", raw), ("err", errors), ("report", report), ("patch", patch), ("code", None)):
            if f"out/{name}" not in tar.getnames():
                continue
            content = tar.extractfile(f"out/{name}").read()
            if target:
                target.write_bytes(content)
            else:
                code = int(content)
    return code


def answer(worker, raw, report):
    if worker["kind"] == "codex":
        return report.read_text(encoding="utf-8") if report.exists() else ""
    text = raw.read_text(encoding="utf-8", errors="replace")
    if worker["kind"] == "command":
        return text
    try:
        data = json.loads(text)
    except ValueError:
        return text[-1500:]
    text = str(data.get("response") or data.get("result") or "")
    return re.sub(r"\]\(file://[^)#]*(?:#(L[\d\-L]+))?\)", lambda m: f" {m[1]}]" if m[1] else "]", text)  # 本机长链接只留行号


def cmd_list(_args):
    for name, worker in load_workers().items():
        why = problem(worker)
        where = f"，在 {worker['host']} 上" if worker.get("host") else ""
        print(f"{'✓' if not why else '✗'} {name}：{worker['label']}，{worker.get('model') or '默认模型'}{where}")
        if why:
            print(f"    现在用不了：{why}")
        else:
            print(f"    擅长：{worker['good_at']}")
            if worker.get("watch_out"):
                print(f"    注意：{worker['watch_out']}")


def cmd_run(args):
    workers = load_workers()
    if args.worker not in workers:
        fail(f"没有叫 {args.worker} 的工人，现有：{'、'.join(workers)}")
    worker = workers[args.worker]
    if problem(worker):
        fail(f"{worker['label']} 现在用不了：{problem(worker)}")
    if not git("rev-parse", "--verify", "-q", "HEAD"):
        fail("先在有提交的 git 仓库里用，方便核对改动")
    folder = Path(".paihuo")
    folder.mkdir(exist_ok=True)
    exclude = Path(os.fsdecode(git("rev-parse", "--git-path", "info/exclude").strip()))
    exclude.parent.mkdir(parents=True, exist_ok=True)
    lines = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
    if ".paihuo/" not in lines.splitlines():
        exclude.write_text(lines + ("" if not lines or lines.endswith("\n") else "\n") + ".paihuo/\n", encoding="utf-8")

    log = folder / "log.md"
    number = len(log.read_text(encoding="utf-8").splitlines()) + 1 if log.exists() else 1
    report, raw, errors = (folder / f"{number}.{end}" for end in ("report.md", "raw.jsonl", "err"))
    prompt = Path(args.task).read_text(encoding="utf-8") + "\n\n---\n" + RULES[args.mode] + "\n"
    host, patch, stuck = worker.get("host"), folder / f"{number}.patch", False
    command, stdin, extra = build(worker, args.mode, args.effort, prompt, Path("../out/report") if host else report)
    env = {**clean_env(worker), **extra}

    job = "探路" if args.mode == "explore" else "写代码"
    title = f"{worker['label']}（{worker.get('model') or '默认模型'}，{args.effort}{f'，在 {host} 上' if host else ''}）"
    print(f"▶ 第 {number} 次派活 {time.strftime('%H:%M')} → {title}\n  在{job}：{args.doing}", flush=True)
    if args.why:
        print(f"  为什么派给它：{args.why}", flush=True)
    before, start = snapshot(), time.time()
    if host:
        code = run_remote(host, command, stdin, raw, errors, report, patch)
        if args.mode == "write" and patch.exists() and patch.stat().st_size:
            stuck = subprocess.run(["git", "apply", "--whitespace=nowarn", str(patch)], stderr=subprocess.DEVNULL).returncode != 0
    else:
        with raw.open("wb") as out, errors.open("wb") as err:
            code = subprocess.run(command, input=stdin.encode() if stdin is not None else b"", stdout=out, stderr=err, env=env).returncode
    seconds, changed = round(time.time() - start), snapshot() != before
    text = answer(worker, raw, report).strip()
    report.write_text(text + "\n", encoding="utf-8")

    test = None
    if args.test and args.mode == "write" and not stuck:
        test = subprocess.run(args.test, shell=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if stuck:
        result = f"改动没能合回本机，多半是这期间本机也改了同一处，补丁留在 {patch}"
    elif code:
        result = f"没跑完（退出码 {code}）"
    elif args.mode == "explore":
        result = "注意：说好只看不改，却动了文件" if changed else "看完了，没动文件" if text else "没有给出结论"
    elif not changed:
        result = "一个文件都没改"
    else:
        result = "没跑测试" if test is None else "测试没过" if test.returncode else "测试通过"
    why = f" | 原因：{args.why}" if args.why else ""
    with log.open("a", encoding="utf-8") as file:
        file.write(f"- {time.strftime('%m-%d %H:%M')} 第 {number} 次 | {title} | {job}：{args.doing}{why} | {seconds} 秒 | {result}\n".replace("\r", " "))

    print(f"■ {worker['label']} 停下了：用时 {seconds} 秒，{result}")
    if text:
        print(f"--- 汇报\n{text[:8000] if args.mode == 'explore' else text[-1500:]}")
    if args.mode == "write" or changed:
        print("--- 改动\n" + git("status", "--short", "-uall", "--", ".", *NOT_PROJECT).decode(errors="replace").rstrip())
    if test is not None and test.returncode:
        print("--- 测试\n" + "\n".join(test.stdout.decode(errors="replace").splitlines()[-20:]))
    if code or not text:
        print("--- 出错信息\n" + errors.read_text(encoding="utf-8", errors="replace")[-800:])
        if os.environ.get("CODEX_SANDBOX_NETWORK_DISABLED"):  # 在沙箱外运行时这个标记也在，所以只能当线索
            print("总指挥是 Codex：如果这条命令还没有申请在沙箱外运行，先申请，沙箱里连不上网")
    if code or stuck:
        sys.exit(1)


def save_mine(name, change):
    HOME.mkdir(parents=True, exist_ok=True)
    mine = HOME / "workers.json"
    saved = json.loads(mine.read_text(encoding="utf-8")) if mine.exists() else {}
    saved[name] = change(saved.get(name, {}))
    mine.write_text(json.dumps(saved, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def cmd_remote(args):
    if args.worker not in load_workers():
        fail(f"没有叫 {args.worker} 的工人")
    host = "" if args.host == "off" else args.host
    if host.startswith("-"):
        fail("ssh 名字不能以 - 开头")
    save_mine(args.worker, lambda old: {**old, "host": host})
    worker = load_workers()[args.worker]
    print(f"{worker['label']} 以后在{f' {host} 上' if host else '本机'}干活")
    print(f"状态：{problem(worker) or '可以用了'}")


def cmd_add(args):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", args.name):
        fail("名字只用小写字母、数字和连字符")
    if args.name in PRESETS and not args.kind:
        worker = dict(PRESETS[args.name])
    else:
        if args.kind not in ("claude", "command") or not args.good_at:
            fail("写明 --kind（claude 或 command）和 --good-at（它擅长什么，派活时靠这句话选人）")
        if args.kind == "claude" and not (args.url and args.model):
            fail("claude 接法要写 --url 和 --model")
        if args.kind == "command" and not args.command:
            fail("command 接法要写 --command，任务会从标准输入传给它")
        worker = {"label": args.label or args.name, "kind": args.kind}
    given = {"label": args.label, "model": args.model, "url": args.url, "command": args.command,
             "good_at": args.good_at, "watch_out": args.watch_out}
    worker.update({key: value for key, value in given.items() if value})
    HOME.mkdir(parents=True, exist_ok=True)
    if worker["kind"] == "claude":
        env_file = HOME / f"{args.name}.env"
        worker["env_file"] = str(env_file)
        if not env_file.exists():
            with os.fdopen(os.open(env_file, os.O_WRONLY | os.O_CREAT, 0o600), "w", encoding="utf-8") as file:
                file.write("# 把 API 密钥填在等号后面，保存即可\nANTHROPIC_AUTH_TOKEN=\n")
    save_mine(args.name, lambda _old: worker)
    print(f"已加入 {worker['label']}。擅长：{worker['good_at']}")
    print(f"状态：{problem(worker) or '可以用了'}")


def cmd_log(_args):
    log = Path(".paihuo/log.md")
    print(log.read_text(encoding="utf-8").rstrip() if log.exists() else "还没派过活")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("list").set_defaults(run=cmd_list)
    commands.add_parser("log").set_defaults(run=cmd_log)
    run = commands.add_parser("run")
    run.add_argument("worker")
    run.add_argument("task")
    run.add_argument("-d", dest="doing", required=True)
    run.add_argument("-w", dest="why", default="")
    run.add_argument("-m", dest="mode", choices=["explore", "write"], default="write")
    run.add_argument("-e", dest="effort", choices=EFFORTS, default="medium")
    run.add_argument("-t", dest="test")
    run.set_defaults(run=cmd_run)
    remote = commands.add_parser("remote")
    remote.add_argument("worker")
    remote.add_argument("host")
    remote.set_defaults(run=cmd_remote)
    add = commands.add_parser("add")
    add.add_argument("name")
    for flag in ("kind", "label", "url", "model", "command", "good-at", "watch-out"):
        add.add_argument(f"--{flag}")
    add.set_defaults(run=cmd_add)
    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
