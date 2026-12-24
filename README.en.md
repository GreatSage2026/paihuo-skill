# paihuo: put your smartest AI in charge

[中文](README.md) | English

Install this skill in the smartest AI agent you have, either Claude Code or Codex. You tell it what you need. It acts as the architect, works out the design, hands the work to cheaper models, and checks the result.

There are two reasons to work this way:

- **No switching between windows.** You explain what you need once, with no copying and pasting.
- **Your best model does only what needs it.** The smartest model usually has the tightest limits, so it spends them on design and checking. Writing lots of code and reading lots of material goes to others.

*Paihuo* (派活) is Chinese for "handing out work". The skill's own instructions and the script's output are in Chinese. You can edit `paihuo/SKILL.md` if you want them in another language.

## Who leads and who does the work

| You have | Lead | Workers |
|---|---|---|
| Claude + Codex or Gemini | Claude | GPT, Gemini |
| Codex + other models | Codex | DeepSeek, Kimi, GLM |
| Codex only | Its strongest model | Its cheaper models, see "Change who does what" |

The lead is responsible for:

1. **Design.** How data is stored, what the API looks like, what happens on errors, the steps, and which files each step changes. All of it goes into a task sheet. The worker follows it and does not have to invent a plan.
2. **Who gets it.** It picks by what each model is good at. By default GPT writes features across several layers, tracks down hard bugs and reviews code. Gemini reads unfamiliar code, long documents, images and video. Models you add are chosen by the "good at" line you wrote.
3. **How hard to think.** `low` for mechanical work, `medium` for features with a clear design, `high` for concurrency, permissions, migrations and hard bugs. `xhigh` and `max` are only used after `high` has failed.
4. **Checking.** The task sheet says in advance how the work will be checked. The lead goes through each check and sends back what fails, at most twice, then fixes the rest itself.

The lead does small jobs itself, because handing them out costs more. It hands out big features that span database, API and web page, high-volume repetitive work, or exploring a large unfamiliar codebase.

## Install

You need macOS or Linux, Python 3, and a git repository with at least one commit. The lead can be Claude Code or Codex. You also need at least one worker: a logged-in `codex` (it can be on a remote server), a logged-in `agy` (Antigravity), or a model you add yourself.

Copy the `paihuo` folder to where your lead looks for skills:

| Lead | All projects | One project |
|---|---|---|
| Claude Code | `~/.claude/skills/` | `.claude/skills/` in the project |
| Codex | `~/.agents/skills/` | `.agents/skills/` in the project |

Codex's sandbox has no network access by default, so when it hands out work it asks you to let `worker.py` run outside the sandbox. Approve that request.

## Use

Say this to the lead:

- "Use paihuo for the following request": it does the design and decides whether to hand it out, and to whom
- "Have Gemini look at this project first" or "Give this job to GPT": you pick the worker
- "What has been handed out?": shows the log

Each time, it tells you who got the job, what they are doing and why. An example, translated:

```
▶ To GPT, writing code (medium): build the CSV import. The design is settled, and it is careful with details.
■ GPT finished in 84 seconds, tests pass. I am checking it now.
```

Task sheets and records are kept in `.paihuo/` in your project. That folder is added to your local git exclude list, so it will not be committed.

## Add DeepSeek, Kimi, GLM or another model

The API addresses and model names for these three are built in, taken from their official docs on 2026-12-24. You only need a key:

| Model | Tell the lead | Get a key |
|---|---|---|
| DeepSeek | "use paihuo to add DeepSeek" | [DeepSeek platform](https://platform.deepseek.com) |
| Kimi | "use paihuo to add Kimi" | [Kimi platform](https://platform.kimi.com) |
| GLM (Zhipu) | "use paihuo to add GLM" | [Zhipu platform](https://open.bigmodel.cn) |

They run through the Claude Code command line, so it must be installed, but you do not need to log in to a Claude account. Each uses its own key and quota. Taking DeepSeek as the example:

1. Tell the lead "use paihuo to add DeepSeek".
2. Open the file it points you to, `~/.config/paihuo/deepseek.env`, and put the key after the equals sign. Do not paste the key into the chat.
3. Say "give DeepSeek a small job to try".

After that, the lead will think of DeepSeek when a suitable job comes up. This setup has been tested against a local mock API, not yet against any of the three real services, so start with a small job.

Other models can be added in two ways. Just give the lead the details:

- **Models with an Anthropic-compatible API**: the API address, the model name, and what you want it to do.
- **Tools with their own command line**: a command that reads the task from standard input and writes its answer to standard output, and what you want it to do. Such a tool manages its own permissions; the script does not add a sandbox.

## Run Codex on a server

If Codex is logged in on another machine, or you do not want it using your computer's resources, put it on a remote server. You still talk to the lead locally, and the changes come back to your computer automatically.

The server needs a logged-in `codex`, plus `git` and `tar`, and `ssh name` must work from your computer without a password. Then tell the lead "use paihuo to have GPT work on my server myserver from now on". It runs (with Codex as the lead, the path is `~/.agents/skills/`):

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

With only a Codex subscription, its strong model can still lead a cheaper one. Add a worker that uses the cheaper model to the same file:

```json
{
  "luna": {
    "label": "GPT-6-Luna",
    "kind": "codex",
    "model": "gpt-6-luna",
    "good_at": "cheap and fast: writes code from a finished design",
    "watch_out": "do not give it work without a clear design"
  }
}
```

## How much it saves

In the current version the lead finishes the design before handing work out. On the same large job (database to web page, 600–700 lines), Claude led 5 runs. No worker had to redo anything, and all 13 acceptance tests written beforehand passed each time.

It did not save much usage. The 2 runs with the final rules averaged $0.80 on the Claude side, 6% less than the $0.855 Opus 5.6 used alone. The 3 runs made while the rules were being tuned used $0.82 to $0.95. Design and checking take usage too, so at this size the gain is mostly less rework. To save usage, look to bigger jobs, repetitive high-volume work and exploring.

Codex has led 1 run: GPT-6.3 Astra did the design and GPT-6-Luna wrote the code, with one round of rework, and all 13 tests passed. Measured on 2026-12-24. With so few runs, treat this as a rough guide.

The figures below are older. Claude was the lead, and that version passed on the request without writing a design. Big jobs saved more, but 6 of 9 needed rework. We ran three requests on the same small project, 30 runs in total, and all passed acceptance tests written beforehand. The figures are average usage on the Claude side only, converted by Claude Code at API prices. They do not include the workers' own usage.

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
- Before handing out work, the script removes the lead's own login details and environment variables whose names look like secrets (such as `GITHUB_TOKEN`, `AWS_SECRET_ACCESS_KEY`, or a database address containing a password). It keeps only what the worker needs for its own login. This goes by name, so unusually named secrets can be missed. If a worker really needs a variable, add `"keep_env": ["NAME"]` to it in `~/.config/paihuo/workers.json`.
- Only environment variables are removed. Key files on your computer, such as `~/.aws` or the project's `.env`, are not isolated, and a worker running on your computer may be able to read them.
- The test command used for checking runs in your normal environment, and it runs code the worker has just written.
- When Gemini explores, "read only" is an instruction in the prompt, not an enforced limit. You are warned if it changes files, but changes to files ignored by git, such as `.env`, are not detected. GPT explores in a read-only sandbox.

To check the script itself: `python3 -m unittest discover tests`
