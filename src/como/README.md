# What is inside `como`?

`como` is a helper that lives in your terminal. You type a question, and it can read files, write files, run commands, look things up, and talk with you until the job is done.

Think of this folder like a backpack. Each smaller folder is a pocket that holds one kind of tool. The helper does not dump the whole backpack on the table at once. It opens the pocket it needs, uses what is inside, and puts it back.

## How one turn works

1. You type something on the `tui` screen.
2. The `harness` starts a turn and keeps the line moving.
3. The `agent` brain asks the AI what to do.
4. If the AI wants a tool, `permissions` may ask you first.
5. `tools` does the work: read, write, run, fetch, and so on.
6. The answer shows up on the screen, and `context` writes it in the notebook.

That loop can happen many times in one turn. The helper might read a file, then run a test, then explain what it found.

## The pockets

### `agent`
This is the brain loop. It talks to the AI, hears “please use a tool,” uses the tool, then talks to the AI again until there is an answer.

Inside this pocket:

- `factory.py` builds the helper and hands it the toolbox.
- `loop.py` runs one turn, including pauses when a tool needs your OK.
- `deps.py` is the helper’s backpack of “right now” facts: where it is working, how to ask you a question, and where to send messages.
- `context_window.py` checks how much the AI can remember at once, so the chat does not overflow.

### `agents`
These are costumes the helper can wear. A costume changes the helper’s job and which tools it may use.

- **build** — does the work: reads, edits, and runs commands.
- **plan** — makes a plan first, and stays careful about changing files.
- **explore** — looks around the project and reports back. This one is a helper-for-the-helper, not the main costume.
- **code-reviewer** — checks work for mistakes.

The `builtin` folder holds the ready-made costume cards. Each card is a Markdown file with a short label at the top and instructions underneath.

### `config`
This is the settings pocket. It reads things like your secret keys, which AI model to use, and whether the Docker playpen is on. Most of those values come from a `.env` file, so you can change them without rewriting the program.

If a secret still says something like `your-key`, this pocket treats it as empty. That way `como` can say “please add your key” instead of failing in a confusing way later.

### `context`
This is the notebook. Every chat gets saved so you can come back later with `--resume`.

If the chat gets too long, this pocket also writes a shorter summary. The helper keeps the important parts and lets go of the extra chatter, like packing a big story onto one index card.

### `entities`
These are the labeled boxes. They give every important thing a clear name and shape, so every other pocket talks about the same ideas in the same way.

Examples:

- a permission slip
- a to-do item
- a skill card
- a costume card
- a “something happened” message for the screen

### `harness`
This is the traffic cop. It decides when a turn starts, when you can interrupt, and how follow-up messages wait in line.

While the helper is busy, you can still type:

- **Enter** — “wait, also do this” while it is working
- **Alt+Enter** — “after you finish, do this next”
- **Esc** — “stop at the next safe moment”

The harness keeps those notes in queues so they do not crash into each other.

### `memory`
This is the remember-me pocket. It reads notes about the project, like `AGENTS.md`, and it writes a short memory when you quit.

Next time you start `como`, those notes come back, so the helper is not meeting the project for the first time again.

### `observability`
This is the “what just happened?” camera. It can send a play-by-play of each turn to Phoenix, so you can watch the helper think and use tools. Locally that viewer is Docker on your machine. On Cloud Run it is the Phoenix service the deploy script starts.

If Phoenix is not running, `como` still works. The camera just stays off.

### `permissions`
This is the ask-first rulebook. Before the helper reads, writes, or runs something, this pocket decides: yes, no, or “ask the human.”

Reading is often allowed. Changing files or running commands usually asks first. You can also pick a mode, like “plan only” or “just do it,” and the rulebook follows that mode.

### `remote`
This pocket is for running `como` on a faraway computer. It can start jobs somewhere else and bring the results back.

Local play on your own machine does not need this pocket.

### `runtime`
This is the “do the job by yourself” mode. You give one task, `como` works without the chat screen, and it prints the answer.

That is handy when you want a single result, like `como run "list the python files"`, instead of sitting in the chat.

### `sandbox`
This is the playpen. When it is on, the helper works inside a Docker box, or inside a Cloud Run sandbox, so experiments stay away from your real project files.

Inside the playpen, the helper can still read, write, and run commands. When the job is done, the work can be handed back as a git branch. If Docker is off, `como` works in the normal project folder.

### `services`
These are helpers that `como` itself uses, not tools the AI picks from a menu.

Right now the main one is `lsp`, which is like a smart index for code:

- “Where is this name defined?”
- “Where else is it used?”
- “What does this thing mean?”
- “Does this file have a mistake?”

The AI can ask for that help through the `lsp` tool, and `como` also uses it after some edits to point out problems.

### `skills`
These are recipe cards. A skill is a short how-to note the helper can pull out when a job matches.

The `builtin` folder holds the cards that ship with `como`, like:

- **commit** — how to save a clean git commit
- **review-diff** — how to review a change

You can also add your own recipe cards in the project. A project card with the same name wins over the built-in one.

### `tools`
This is the toolbox the AI can pick from. Each tool does one job:

- **read / glob / grep** — look at files and search
- **write / edit** — change files
- **bash** — run a command
- **web_fetch** — read a web page
- **todo_write** — keep a checklist
- **ask_user** — ask you a question when the job is unclear
- **lsp** — look up code
- **agent** — send helper-explorers to look around
- **skill** — open a recipe card

Some tools wait for your OK. Some, like asking you a question, do not need a second permission slip.

### `tui`
This is the screen you see. TUI means “terminal user interface”: the chat lives in the terminal window, not in a web browser.

It draws the streaming answer, the permission questions, and the little panels. It also listens while you type, even while the helper is still working.

### `gui`
This is the browser console. `como gui` opens a local page that can send one task to the self-hosted harness, the Docker sandbox, or the Cloud Run job, then show the log and the answer.

## Loose papers in the backpack

Some files sit next to the pockets:

- `cli.py` — the front door. Typing `como` starts here.
- `logging.py` — the diary that writes quiet notes for grown-ups debugging later. On a laptop those notes stay in `.como/logs/como.log`. On Cloud Run they also go to stdout, so Cloud Logging keeps them after the job ends.
- `frontmatter.py` — the sticker reader for the top of skill and agent cards.
- `__main__.py` — lets Python start `como` as a program.
- `__init__.py` — the backpack label that says “this is the `como` package.”
