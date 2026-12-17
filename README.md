![panteon](https://raw.githubusercontent.com/szholobetsky/simrgl/main/images/logo/panteon.png)

# panteon

The SIMARGL pantheon in one install - fourteen tools for working on software with small local models -
and five commands that keep every copy of them healthy: **install**, **status**, **update**, **doctor** and **uninstall**.

panteon writes no code of its own into the tools. It is a list of the tools (the package's dependencies)
and a small command that finds every place they are installed on this computer and looks after each one
the way it was installed.

## What it does

```
pip install panteon          # every tool, one command
panteon install              # only what this computer still lacks (pipx: the hidden commands)
panteon status               # every copy of every tool here, against PyPI
panteon update               # bring each copy up to the latest release, the way it was installed
panteon doctor               # what this computer has and lacks: Python, PATH, Ollama's models, autostart
panteon uninstall            # every tool off this computer, from every environment (pipx too)
```

- **install** looks for each tool's command and puts in only those it does not find - one missing tool
  means one install. Into panteon's own environment; with pipx it also shows the commands
  `pipx install panteon` keeps hidden.
- **status** finds every Python environment that holds a tool - each tool's command on PATH (every copy,
  also one shadowed by another), the Python its launcher runs, pipx's venvs, panteon's own - and shows
  each tool's version there against the latest on PyPI.
- **update** updates each environment the way it was installed: pipx through `pipx runpip`, a venv, a
  conda env or a Python of its own through its `pip`; only the pantheon's own packages are named, anything
  else moves only when a new release needs it. It never touches an editable install (a developer's git
  clone) and never a system Python the OS manages.
- **doctor** changes nothing. It reads what is there and says what is missing and how to fix it - the
  environments, PATH and git, Ollama at every address the tools' settings name (and which models it has
  by class: chat, embedding, decision, vision, thinking, tools), whether vyrii and syryn start with the
  system, which pages answer on the pantheon's ports.
- **uninstall** is update the other way round: every environment that holds a tool, each the way it was
  installed. What the tools wrote and the libraries they pulled in stay.

## Install

**Windows, macOS, a virtual environment:**

```
pip install panteon
```

**Linux (Ubuntu, Xubuntu, Debian, ...):** the system Python is managed by the OS (PEP 668) and pip may not
install into it - use pipx:

```
sudo apt install pipx
pipx ensurepath                          # then open a new terminal
pipx install panteon
panteon install
```

pipx makes only the main package's own command visible: after `pipx install panteon` every tool is in
panteon's venv, but only `panteon` is a command. `panteon install` shows the rest (`pipx inject
--include-apps`); `pipx install --include-deps panteon` does the same in one step. The commands stay
pipx's: `pipx uninstall panteon` takes them away again.

**The heavy parts** (sentence-transformers / torch for simargl's local models, gensim for boyan's
translator, the MCP servers) are an extra:

```
pip install "panteon[full]"
```

Without them everything works through Ollama: simargl and radogast embed with an Ollama embedding model
(`ollama pull granite-embedding:30m`).

| Tool | Web page |
|---|---|
| vyrii | http://127.0.0.1:5000 |
| alkonost | http://127.0.0.1:8090 |
| magura | http://127.0.0.1:8092 |
| mokosh | http://127.0.0.1:8093 |
| boyan | http://127.0.0.1:8094 |
| gamayun | http://127.0.0.1:8095 |
| chur | http://127.0.0.1:8096 |
| svitovyd | http://127.0.0.1:8097 |
| simargl | http://127.0.0.1:8099 |

Every page listens on this computer only (127.0.0.1) until it is started with `--bind 0.0.0.0` - see
"Open it to the network" in that tool's README. syryn (the Bluetooth beacon) is installed on Linux only.

## panteon install

```
panteon install [-y] [--dry-run]
```

A tool counts as present when its command runs - any copy on PATH (also a tool installed on its own,
`pipx install vyrii`, or a developer's clone), or in pipx's folder. Only the others are put in, into the
environment panteon itself runs in:

| panteon runs in | the tool is in it, no command | the tool is not there |
|---|---|---|
| pipx's venv | `pipx inject --include-apps --force panteon <tool>` | `pipx inject --include-apps panteon <tool>` |
| a venv, conda, a Python of its own | its scripts folder is not on PATH: said, not changed | `<python> -m pip install <tool>` (`--user` when panteon is) |
| a system Python the OS manages | nothing: `pipx install panteon`, then `panteon install` | the same |

It shows the plan and asks first. `panteon status` and `panteon update` begin with one line while a tool's
command is not found: `Not found on this computer: boyan, magura  -> panteon install`.

## panteon status

```
panteon status              # --offline: do not ask PyPI;  --json
```

```
pipx:panteon   [pipx; Python 3.12.3]
  python: /home/me/.local/share/pipx/venvs/panteon/bin/python
  vyrii              0.1.27     -> 0.1.28 on PyPI
  simargl            0.1.11     latest
  ...
```

## panteon update

```
panteon update              # shows the plan, asks
panteon update -y           # without asking
panteon update --dry-run    # the plan only
panteon update --only vyrii,khors
```

| Environment | How it is updated |
|---|---|
| pipx venv | `pipx runpip <venv> install -U <the pantheon's packages in it>` |
| venv, conda env | `<its python> -m pip install -U ...` |
| a Python of its own (Windows) | `<python> -m pip install -U ...` (`--user` when the packages are in the user site) |
| a system Python the OS manages (PEP 668) | nothing - pip refuses it; panteon never adds `--break-system-packages` and says to use pipx |
| an editable install (`pip install -e`, a git clone) | skipped - pip would put the PyPI copy in place of the clone |

Every package is shown with its version here and the one on PyPI, also when nothing is newer. A version that is
only in a tool's repository, not released to PyPI yet, is not seen.

Pages that answer on their default ports are listed before the update: restart them after it (on Windows
stop them first - a running program cannot be replaced).

## panteon uninstall

```
panteon uninstall [-y] [--dry-run] [--only a,b] [--editable]
```

Takes every pantheon tool off this computer at once - from every environment `panteon status` finds,
each the way it was installed. It shows the plan and asks first.

| where the tool is | what is run |
|---|---|
| a pipx venv of its own (`pipx install vyrii`, `pipx install panteon`) | `pipx uninstall <venv>` - the venv, its commands, everything injected into it |
| another pipx venv that holds it | `pipx uninject <venv> <tools>` |
| a venv, a conda env, a Python of its own | `<python> -m pip uninstall -y <tools>` |
| a system Python the OS manages (PEP 668) | nothing - pip refuses it; the OS's package manager put it there |
| an editable install (`pip install -e`, a git clone) | kept; `--editable` takes pip's link away, the clone stays on disk |

`--only vyrii,gamayun` takes away only those (a command's name is enough: gamayun = gamayun-ontology);
a pipx venv then stays and loses only them.

Never removed: what the tools wrote (`~/.vyrii`, `~/.chur`, a project's `.simargl`, `.chur` ...) and the
libraries they pulled in (flask, numpy ...). Stop the pages that are running first: they are listed, and on
Windows a running program cannot be removed. For the same reason panteon's own environment comes last and,
on Windows, its very last step (`pipx uninstall panteon`, or pip uninstall of panteon itself) is printed
for you to run once panteon has finished.

## panteon doctor

```
panteon doctor              # --json
```

```
[Ollama]
  ok    http://127.0.0.1:11434 (this computer): 27 model(s)
  ok      chat: ministral-3:3b, granite4.1:3b, qwen3:1.7b +11
  ok      embedding: granite-embedding:30m, bge-m3:latest +7
  note    no vision model at http://127.0.0.1:11434 - used by pictures in a chat
  WARN  http://192.168.1.50:11434 (1bcoder) does not answer
        -> start Ollama there (ollama serve), or fix the address in that tool's settings

[Autostart]
  note  vyrii is not set to start with the system (if this computer should serve it, add it)
        -> Linux: a systemd user unit ... ; Windows: Task Scheduler 'At log on' ... ; macOS: a LaunchAgent
```

- **Python**: every environment holding a tool; Python older than 3.10; a tool in a system Python the OS
  manages; an editable install running from a git submodule copy; editable installs whose recorded version
  is older than their clone's; folders pip left half removed (`~name-x.y.dist-info`).
- **PATH**: an installed tool whose command is not on PATH (`panteon install` shows it); pipx's folder
  not on PATH (`pipx ensurepath`); git (mokosh, svitovyd, boyan and vyrii's Git need it).
- **Ollama**: every address the tools' own settings name (this computer, `$OLLAMA_HOST`, 1bcoder's
  `config.yml`, simargl's Settings, jev, radogast) - does it answer, and which models it has by class, read
  from Ollama's own `capabilities`. No chat or no embedding model is a warning; a model a tool is set to
  (1bcoder, jev, simargl's new indexes) must be there. An OpenAI-compatible server (llama.cpp, LM Studio)
  in 1bcoder's config is asked for its models.
- **Autostart**: vyrii, and syryn on Linux - started with the system? (Linux: systemd units,
  `~/.config/autostart`, `@reboot`; Windows: the Startup folders, the Run keys, Task Scheduler; macOS:
  LaunchAgents.) Not found = a note with how to add it; panteon adds nothing itself.
- **Ports**: which pantheon pages answer now, and a default port held by something else.

The exit code is 1 when there is a warning - usable in a script.

## For developers

```
pip install -e . --no-deps      # the tools stay the editable clones they are
python -m pytest tests
```

A new tool = one line in `panteon/tools.py` (package, commands, default port) and one in
`pyproject.toml`'s dependencies.

---

## Part of the SIMARGL toolkit

panteon is one of fifteen tools that together form an **intellectual development support system** - it installs and looks after the other fourteen:

| Tool | Role |
|---|---|
| **[simargl](https://github.com/szholobetsky/simargl)** | Task-to-code retrieval — given a task description, finds which files and modules are likely affected, using semantic similarity over git history |
| **[svitovyd](https://github.com/szholobetsky/svitovyd)** | Project map — scans any codebase and produces a structural map of definitions and cross-file dependencies; queried from the CLI, a web UI with a layered map, or an MCP server |
| **[1bcoder](https://github.com/szholobetsky/1bcoder)** | AI coding assistant for small local models — surgical context management, agents, parallel inference, proc scripts |
| **[yasna](https://github.com/szholobetsky/yasna)** | Session memory — indexes conversations from all AI agents so you can find what was discussed, when, and where |
| **[radogast](https://github.com/szholobetsky/radogast)** | Context drift monitor — measures how far an AI agent's conversation has drifted from the original task |
| **[vyrii](https://github.com/szholobetsky/vyrii)** | Local AI web UI — chat, translate, web research, RAG and file management in the browser (Flask); powered by Ollama or any OpenAI-compatible backend |
| **[syryn](https://github.com/szholobetsky/syryn)** | Bluetooth identity beacon for headless devices — the device's IP is its Bluetooth name; hostname, mDNS and network interfaces on request |
| **[alkonost](https://github.com/szholobetsky/alkonost)** | Browser cockpit for 1bcoder's flows — the `deepagent_*` spec pipeline (plan tree → specs → task board) and the glossary (build, browse, search), tuned for small local models |
| **[gamayun](https://github.com/szholobetsky/gamayun)** | Statistical ontology without an LLM — builds triples of terms, identifiers, files and modules from task history or a folder of documents and code; every triple carries its significance test |
| **[mokosh](https://github.com/szholobetsky/mokosh)** | Dataset gathering — commits of a git repository and the tasks of its tracker (Jira, GitHub, GitLab, YouTrack) in one SQLite database that the other tools read |
| **[magura](https://github.com/szholobetsky/magura)** | The image of a term across the code, without a build — glossary term → code names → files; the consensus of simargl, gamayun, svitovyd, the glossary and boyan with each source's singles; a field traced through the layers |
| **[boyan](https://github.com/szholobetsky/boyan)** | The project's own vocabulary — the names a project uses for its parts, learned from its files and task history without an LLM, and a translator (word2vec on the project) from anyone's words to those names and their files; magura's fifth, independent source |
| **[khors](https://github.com/szholobetsky/khors)** | Markdown document editor inside vyrii and alkonost — write beside the chat, a small local model rewrites the selection or writes at the cursor (shown as a diff to accept), Save as md / ODT / ODP in a theme with formulas and diagrams as LibreOffice objects |
| **[chur](https://github.com/szholobetsky/chur)** | Projects as folders of md files — a table of your projects with their fields (sort, filter, saved views), a full-text search that shows the place, the values used in each field, and the same words in the other tools' records (yasna, 1bcoder, alkonost, vyrii); no database, the files are the only truth |
| **[panteon](https://github.com/szholobetsky/panteon)** | The pantheon in one install — `pip install panteon` (Linux: `pipx install panteon`, then `panteon install`) brings every tool; `panteon status` / `update` find every copy on the computer and update each the way it was installed; `panteon doctor` checks Python, PATH, Ollama's models by class and the autostart of vyrii and syryn |

- **simargl** finds the code related to a task by vector search over the task history (embeddings).
- **svitovyd** answers: *how is the code structured and what depends on what?*
- **1bcoder** answers: *how do I work with local models efficiently?*
- **yasna** answers: *where did I already discuss this?*
- **radogast** answers: *is the AI agent still on track toward the goal?*
- **vyrii** answers: *how do I access all of this through a browser?*
- **syryn** answers: *what is the address of this headless device?*
- **alkonost** answers: *how do I turn one task description into a reviewed, working plan — and see the project's glossary — without a big model or a big context window?*
- **gamayun** finds the code related to a task through an ontology of significant links between words, files and modules (no LLM).
- **mokosh** prepares the initial dataset from version control and the issue tracker.
- **magura** answers: *where does this business term live in the code, and which files do all the tools point to?*
- **boyan** answers: *what does this project call the thing I am describing, and where does it live?*
- **khors** answers: *how do I turn a chat, a plan or my notes into a document I can hand over — a text or slides — with a small model's help?*
- **chur** answers: *what am I working on, what did I decide in each project, and where did I write it down?*
- **panteon** answers: *how do I install, update and check all of this in one go?*

Together they cover the full development loop: gather the history, understand the codebase, find relevant history, work with AI locally, remember what was decided, and verify the context stays on target.

The name is the whole pantheon at once. The tools carry the names of the figures of Slavic mythology -
Simargl the winged guardian, Svitovyd with four faces, the birds Sirin, Alkonost and Gamayun, Mokosh the
spinner, Magura the warrior maiden, Boyan the bard, Radogast, Khors, Yasna, the land of Vyrii - and the
pantheon (пантеон) is all of them gathered in one place, as on the picture above.

---

## License

MIT. See [LICENSE](LICENSE).

## About

This is research software: it was made and is studied as part of a PhD research, and its methods are
measured in the experiments of the [simrgl](https://github.com/szholobetsky/simrgl) repository.

(c) 2026 Stanislav Zholobetskyi, Oleh Andriichuk  
Institute for Information Recording, National Academy of Sciences of Ukraine, Kyiv  
PhD research: «Intelligent Technology for Software Development and Maintenance Support»
