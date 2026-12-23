# paihuo: you say what you need, Claude hands out the work

[中文](README.md) | English

Claude, GPT and Gemini are each good at different jobs, but copying and pasting between several windows is tiring. With this Claude Code skill you describe what you need in Claude Code only. Claude decides whether to do it itself or hand it out, who gets it and how much reasoning effort to use, then checks the result.

*Paihuo* (派活) is Chinese for "handing out work". The skill's own instructions and the script's output are in Chinese. You can edit `paihuo/SKILL.md` if you want them in another language.

## It decides three things for you

**1. Whether to hand it out.** Claude does small jobs itself, because handing them out costs more. It hands out big features that span database, API and web page, or exploring a large unfamiliar codebase.

**2. Who gets it.**

| Who | Default jobs |
|---|---|
| Claude | Understanding the request, planning, UI polish, checking the result |
| GPT (Codex) | Features across several layers, backend logic, hard bugs, code review |
| Gemini (Antigravity) | Exploring: unfamiliar code, long documents, images and video |
| Models you add | Whatever you wrote as "good at" when you added them |

**3. How hard to think.** `low` for mechanical work, `medium` for ordinary features, `high` for concurrency, permissions, migrations and hard bugs. `xhigh` and `max` are only used after `high` has failed.

This split is a starting point, not a verdict. Models change quickly, so adjust it to your own experience. See "Change who does what" below.

## Install

You need macOS or Linux, Claude Code, Python 3, and a git repository with at least one commit. You also need at least one worker: a logged-in `codex` (it can be on a remote server), a logged-in `agy`, or a model you add yourself. One is enough; Claude works with whoever is available.

Copy the `paihuo` folder to `~/.claude/skills/` for all projects, or to `.claude/skills/` inside one project.

## Use

Say this in Claude Code:

- "Use paihuo for the following request": Claude decides whether to hand it out, and to whom
- "Have Gemini look at this project first" or "Give this job to GPT": you pick the worker
- "What has been handed out?": shows the log

Each time, it tells you who got the job, what they are doing and why. An example, translated:

```
▶ To GPT, writing code (medium): build the CSV import. Lots of edge cases, and it is careful with those.
■ GPT finished in 84 seconds, tests pass. I am checking it now.
```

Records are kept in `.paihuo/` in your project. That folder is added to your local git exclude list, so it will not be committed.

## Add DeepSeek or another model

DeepSeek suits high-volume work with clear rules that is easy to check, such as bulk renames, adding comments and tests, or tidying data. It is a pay-as-you-go API, so first get a key from the [DeepSeek platform](https://platform.deepseek.com). There is nothing else to install: it runs through the Claude Code already on your computer, with DeepSeek's model behind it.

1. Tell Claude "use paihuo to add DeepSeek".
2. Open the file it points you to, `~/.config/paihuo/deepseek.env`, and put the key after the equals sign. Do not paste the key into the chat.
3. Say "give DeepSeek a small job to try".

After that, Claude will think of DeepSeek when a suitable job comes up. This setup has been tested against a local mock API, not yet against the real DeepSeek service.

Other models can be added in two ways. Just give Claude the details:

- **Models with an Anthropic-compatible API**: the API address, the model name, and what you want it to do.
- **Tools with their own command line**: a command that reads the task from standard input and writes its answer to standard output, and what you want it to do. Such a tool manages its own permissions; the script does not add a sandbox.

## Run Codex on a server

If Codex is logged in on another machine, or you do not want it using your computer's resources, put it on a remote server. You still talk to Claude Code locally, and the changes come back to your computer automatically.

The server needs a logged-in `codex`, plus `git` and `tar`, and `ssh name` must work from your computer without a password. Then tell Claude "use paihuo to have GPT work on my server myserver from now on". It runs:

```bash
python3 ~/.claude/skills/paihuo/worker.py remote codex myserver
```

To switch back, use `off` instead of `myserver`.

- Each time, the project is packed and sent to a temporary folder on the server. Only the changes and the report come back, and the temporary folder is then deleted.
- Files ignored by git, such as `.env` and `node_modules`, are not uploaded, so tests may not run on the server. The test command given with `-t` runs on your computer.
- Stay connected and keep your laptop open while it works. If the connection drops, that run is lost.
- If you changed the same place locally in the meantime and the changes cannot be merged, your files are not overwritten. The patch is kept in `.paihuo/`.
- Antigravity needs a server that allows its sandbox. Ubuntu 24 does not by default, so keep it on your computer. Models added with a key, such as DeepSeek, also run only on your computer, and the key is never uploaded.

## Change who does what

The defaults are in `paihuo/workers.json`. Put your changes in `~/.config/paihuo/workers.json` so that upgrading the skill does not overwrite them. For example, to change GPT's model and turn Gemini off:

```json
{
  "codex": {"model": "gpt-6.2-sol"},
  "gemini": {"off": true}
}
```

## How much it saves

Saving usage is a side benefit, and it only shows on big jobs. We ran three requests on the same small project, 30 runs in total, and all passed acceptance tests written beforehand. The figures are average usage on the Claude side only, converted by Claude Code at API prices. They do not include the workers' own usage.

| Request | Opus 5.6 alone | Handed to GPT | Handed to Gemini |
|---|---|---|---|
| Small: fix a paging bug | $0.164 | $0.182 (11% more) | $0.182 (11% more) |
| Medium: add CSV import, 200+ lines | $0.386 | $0.374 (3% less) | $0.348 (10% less) |
| Large: database to web page, 600–700 lines | $0.855 | $0.576 (33% less) | $0.699 (18% less) |

Handing out work is slower. The large job took Opus about 3 minutes alone, GPT 5–8 minutes and Gemini 12–13 minutes. Measured on 2026-12-23 with a version from before the who-does-what table was added, using Claude Code 2.1.355, GPT-6.3 Astra (medium) and Gemini Neon (high).

Exploring was tested separately, by asking in a real project where three notifications should be added and what to watch out for, twice per approach. Claude reading by itself averaged $0.93 and about 1 minute. Gemini exploring first and Claude checking averaged $0.57 and about 2.5 minutes. The main conclusions matched. With so few runs, treat this as a rough guide.

## Security

- Your request and project code are sent to the company behind the model you choose. For confidential projects, check that this is allowed first.
- GPT, Gemini and models added through an API run in a sandbox, only change the current project and do not commit to git. When exploring they are told only to read, and you are warned if files changed.
- Keys you add stay in your own file. The script refuses to run if other users can read that file.
- Before handing out work, the script removes Claude's login details and environment variables whose names look like secrets (such as `GITHUB_TOKEN`, `AWS_SECRET_ACCESS_KEY`, or a database address containing a password). It keeps only what the worker needs for its own login. This goes by name, so unusually named secrets can be missed. If a worker really needs a variable, add `"keep_env": ["NAME"]` to it in `~/.config/paihuo/workers.json`.
- Only environment variables are removed. Key files on your computer, such as `~/.aws` or the project's `.env`, are not isolated, and a worker running on your computer may be able to read them.
- The test command used for checking runs in your normal environment, and it runs code the worker has just written.
- When Gemini explores, "read only" is an instruction in the prompt, not an enforced limit. You are warned if it changes files, but changes to files ignored by git, such as `.env`, are not detected. GPT explores in a read-only sandbox.

To check the script itself: `python3 -m unittest discover tests`
