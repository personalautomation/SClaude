# AI SDLC in practice: a step-by-step start

https://sclaude.dev/materials/sclaude-in-depth.html · updated 2026-12-16

How the harness works, in 21 slides. Then a step-by-step tutorial: install the tools, set up a product, and take one real feature from an issue through plan, code, AI code review, QA and production, with what to check after every command.

![The deck's cover: Scalable AI coding, from AI experiments to a controlled, repeatable engineering workflow](https://sclaude.dev/media/decks/sclaude-in-depth.jpg)

[Open the deck full screen →](https://sclaude.dev/presentations/sclaude_in_details.html)

Page through with the arrow keys; on a phone the slides stack into one column.

## What it covers

- **What we tried first**, with plenty of budget, and the lesson that survived: do not make the model the process engine.
- **One feature, one fixed path**, every feature in a sandbox of its own, and each step with its own model, permissions and way out.
- **Six habits that cut the token bill**, and how the flow holds up on bad days.
- **AI review**: the four ways review goes wrong and how the harness avoids them; the person gets a decision, not a wall of comments.
- **Tools locked down at the start**, on purpose, and loosened on evidence.
- **Three feedback loops on three horizons**, the retrospective as the way a team learns, and where each lesson ends up.
- **One copy for everybody, one record per feature** — doable, controllable, affordable.

## AI SDLC in practice, step by step

How to start using SClaude, in 7 minutes: one real feature from an empty machine to production, every step and why it is there. With subtitles.

The deck shows how SClaude works. This guide shows how to start using it, from an empty computer to a feature in production. We wrote it for someone who has never opened a Linux terminal. If you have, skim the boxes and run the commands.

Every step says first why we do it. Then it gives the command, and then how to see that the command worked. Every few steps a short video shows the real terminal. Nothing in the videos was staged. We recorded them on a fresh Ubuntu 24.04 machine with a made-up user, `alex`, and a made-up product, Pocket Expenses. Under WSL on Windows the commands and the answers are the same.

You need about an hour, and three accounts:

- **GitHub**, free. Your code, the tasks and the board live there.
- **Claude**, a Pro or Max subscription. Every step of the work is a Claude Code session.
- **Vercel**, free (Hobby). Only if you want previews and production deploys. Without it, SClaude still plans, builds, reviews and merges.

> #### Or ask Claude
>
> Several steps below can also be done by asking Claude in plain words. We show the request in boxes like this one. Both ways end in the same place; choose the one you are more comfortable with.

### Why the demo has no database

The demo keeps its data in the browser, with no database. That keeps the guide short: no second account, no Docker, no database keys. The task asked for nothing more ("no accounts yet"), and in step 12 Claude recommended the browser's own storage for that reason.

A real product usually has a database, and SClaude supports Supabase natively. SClaude was built on Next.js, Supabase and Vercel, and is used on that stack every day. Add `"supabase"` to `integrations` in the config, and SClaude also takes care of the database:

- **A database for every feature.** Each feature gets its own Supabase stack in Docker, filled from your seed or a copy of your local data, and removed with the feature. Two features never change each other's data.
- **Migrations in the right order.** A feature's migrations go to the preview's database before its tests, and to production only after the ship. A session is never allowed to apply them to production itself.
- **Rollback with the database in mind.** When production's tests fail, SClaude rolls the release back. It undoes a migration only where its undo can really run, and shows you the SQL and asks first.
- **Keys by rights.** A session that only reads gets a read-only token. A change goes through `sclaude supabase --write`.

How to set it up: [Setting up](https://github.com/personalautomation/SClaude/blob/main/docs/setup.md) and the database part of [the config guide](https://github.com/personalautomation/SClaude/blob/main/docs/config.md).

## Step 0: Linux on Windows (WSL)

SClaude runs on Linux and macOS. On Windows it runs in WSL: a real Linux that Windows starts for you, with its own terminal. Skip this step on Linux or a Mac.

Open **PowerShell as administrator** (right-click the Start button, then "Terminal (Admin)") and run:

```
wsl --install -d Ubuntu-24.04
```

Restart the computer when it asks. Then open **Ubuntu** from the Start menu. The first time, it asks for a user name and a password. Pick a short user name in lower case. Remember the password: Linux asks for it when a command needs administrator rights (`sudo`).

Check: in PowerShell, `wsl -l -v` lists `Ubuntu-24.04` with `VERSION 2`. In the Ubuntu window, `systemctl --version` prints a version. If it says that systemd is not running, add `[boot]` and `systemd=true` to `/etc/wsl.conf`, run `wsl --shutdown` in PowerShell, and open Ubuntu again.

> Everything from here on is typed in the Ubuntu window, not in PowerShell. Keep your projects inside Linux (`~/projects`), not on `C:\`: files on the Windows drive are many times slower for Linux tools.

## Step 1: a folder and the basic tools

A folder for your projects keeps them in one place. The basic tools are what every later command builds on: `git` keeps the history of your code, `curl` downloads installers, `tmux` keeps a terminal alive, `ffmpeg` cuts a frame out of a demo's video when you point at a moment, and `libatomic1` is a small library that Node.js needs on a bare Ubuntu.

```
mkdir -p ~/projects && cd ~/projects
sudo apt-get update
sudo apt-get install -y git curl tmux ffmpeg libatomic1
```

Check: the prompt now ends with `~/projects$`, and `git --version; curl --version | head -1; tmux -V; ffmpeg -version | head -1` prints four versions.

The folder and the basic tools on a fresh machine. 36 seconds.

## Step 2: install SClaude

One line downloads SClaude into `~/sclaude` and sets it up: its commands, the Claude Code skills it uses, and a small background timer that watches GitHub for your QA's answers.

```
curl -fsSL https://sclaude.dev/install | bash
```

It asks three questions. Each is answered with one key:

- **Updates.** `1 notify` is the safe choice: every start tells you what is new, and you take it with `sclaude update` when you have read it.
- **Sending fixes back.** SClaude can improve itself while it works (you will see this below). `1 ask` means nothing leaves your machine without your yes.
- **Checking a fix for your product's details.** `1 ask` again: before a fix goes out, you see any line that names your product.

The installer puts its commands in `~/.local/bin`. A new folder is only picked up by a new terminal, so load your profile once:

```
source ~/.profile
```

Check: `sclaude --help` prints the list of commands, and `systemctl --user list-timers sclaude-watch.timer` shows the timer with its next run.

Now ask SClaude what is still missing. `sclaude doctor` checks the machine and prints each gap with the command that fixes it. On a fresh machine it misses Claude Code, the GitHub command line and your name for commits. The next steps fill these in.

```
sclaude doctor
```

The install, its three questions, and the first look of `sclaude doctor`. 45 seconds.

## Step 3: the tools SClaude drives

SClaude does not write code itself. It runs four programs in the right order: GitHub's command line for issues and pull requests, Claude Code for the work, Node.js for a typical web app and its tests, and Vercel's command line for previews and production.

**GitHub's command line (`gh`)**, from GitHub's own package list:

```
sudo mkdir -p -m 755 /etc/apt/keyrings
curl -fsSL https://cli.github.com/packages/githubcli-archive-keyring.gpg | sudo tee /etc/apt/keyrings/githubcli-archive-keyring.gpg >/dev/null
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/githubcli-archive-keyring.gpg] https://cli.github.com/packages stable main" | sudo tee /etc/apt/sources.list.d/github-cli.list >/dev/null
sudo apt-get update && sudo apt-get install -y gh
```

Check: `gh --version`.

**Claude Code**, from its official installer:

```
curl -fsSL https://claude.ai/install.sh | bash
```

Check: `claude --version`.

**Node.js**, through nvm, which keeps Node versions inside your home folder, so no `sudo` is needed later:

```
curl -fsSL https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.3/install.sh | bash
source ~/.nvm/nvm.sh && nvm install --lts
```

Check: `node -v; npm -v` prints two versions.

**Vercel's command line**, if you will deploy there:

```
npm install -g vercel
```

Check: `vercel --version`.

Last, let SClaude's background parts keep running after you close the terminal. Without this, Linux stops them with your last window, and SClaude stops watching for QA.

```
sudo loginctl enable-linger $USER
```

Check: `loginctl show-user $USER --property=Linger` prints `Linger=yes`.

gh, Claude Code, Node.js and the Vercel CLI, each followed by its check. Two minutes.

## Step 4: sign in, and say who you are

Each tool acts in your name, so each needs you to sign in once. None of them asks for a password in the terminal: each shows a short code, and you confirm it in your browser.

**GitHub.** The `project` permission lets SClaude move your issue across the board as the work goes:

```
gh auth login -h github.com -p https -w -s project
```

It prints a one-time code. Open [github.com/login/device](https://github.com/login/device), type the code, and press "Authorize".

Check: `gh auth status` says "Logged in to github.com account …" and lists `project` among the token scopes.

**Your name on commits**, and a short name SClaude puts on your branches and test data. The last line makes git call the first branch `main`, as GitHub does:

```
git config --global user.name "Alex"
git config --global user.email you@example.com
git config --global sclaude.developer alex
git config --global init.defaultBranch main
```

Check: `git config --global --get-regexp "user|sclaude|init"` prints the four values.

Signing in to GitHub with a code, and the four git settings.

**Claude Code.** Run `claude` once. It asks for a colour theme and how you pay: choose "Claude account with subscription". It prints a link; open it, sign in, and paste the code it gives you back into the terminal. Then it asks whether you trust the folder you are in. Your home folder is fine.

The doctor also asks for two Claude Code settings: SClaude's steps run shell commands and work without stopping on every permission question. SClaude brings its own bans for what a step must not do, so these two settings are the base its rules are built on. Granting them is your decision.

> #### Or ask Claude
>
> Claude is open anyway, so ask it to make the change:
>
> ```
Set up my user settings for sclaude: in ~/.claude/settings.json add "Bash" to
permissions.allow and set permissions.defaultMode to "auto". Keep everything else
in the file, then show me the permissions block.
```
>
> It edits the file, keeps the rest, and shows the result. Type `/exit` to leave Claude.

**Vercel.** The same way, with a code in the browser:

```
vercel login
```

Check: `vercel whoami` prints your account and your team.

Claude Code's first start, the settings changed by asking Claude, Vercel's sign-in, and the browser Claude checks its work in (next step).

## Step 5: a browser for Claude, and a green doctor

In step 2 of every feature Claude opens the page it built and looks at it, like a person would. For that it needs a browser and a way to drive it. The browser comes from Playwright; the link is the chrome-devtools MCP server, added once for all your projects:

```
npx -y playwright install --with-deps chromium
claude mcp add --scope user chrome-devtools -- npx -y chrome-devtools-mcp@latest --browserUrl http://127.0.0.1:9222
```

Check: `claude mcp get chrome-devtools` says "Connected". Then run the doctor again: every line of the required part is a tick, and it ends with "Nothing is missing that sclaude needs".

```
sclaude doctor
```

On WSL the browser window opens on your Windows desktop, through WSLg. You can watch Claude click through your page. The demos of step 14 use Playwright too: your product's own copy, once its e2e tests are set up (step 7).

The browser link checked, and `sclaude doctor` with nothing missing.

## Step 6: your product's repository

SClaude works on a product that lives in a GitHub repository: the tasks, the pull requests and the board are all there. If your product is already on GitHub, clone it into `~/projects` with `gh repo clone <owner>/<name>` and go to step 7. If you have no product yet, make one now. Choose the way you like:

In the terminal

One command makes the repository on GitHub and clones it into the current folder:

```
cd ~/projects
gh repo create sclaude-demo-expenses --public --clone
cd sclaude-demo-expenses
```

Check: `git remote -v` shows the address of your new repository twice (fetch and push).

In the browser

Open [github.com/new](https://github.com/new). Type a name, pick Public or Private, leave README, .gitignore and license off (the app's generator below makes its own), and press "Create repository". Then, in the terminal:

![GitHub's form for a new repository: owner, the name my-product, a one-line description, visibility Public, README off](https://sclaude.dev/media/guide/gh-new-repo.webp)

GitHub's "Create a new repository" form.

```
cd ~/projects
gh repo clone <your-account>/<name>
cd <name>
```

Check: `git remote -v` shows the same address as the page of the repository.

An empty repository needs an app in it. A fresh Next.js app is one command, then a check that it builds, and the first commit:

```
npx -y create-next-app@latest . --ts --eslint --tailwind --app --src-dir --no-import-alias --use-npm --yes
npm run build
git add -A && git commit -m "A fresh Next.js app" && git push -u origin main
```

Check: `npm run build` ends with the list of routes and no error; `git log --oneline origin/main` shows your commit on GitHub's side.

The repository made from the terminal, a Next.js app in it, built and pushed.

## Step 7: the tests, every kind

Tests are what let SClaude say "done" without you reading every line. Each kind catches a different mistake, and SClaude runs each at the stage where it is cheapest:

| Kind | What it catches | Command in the demo | When SClaude runs it |
|---|---|---|---|
| typecheck | a value of the wrong type, a misspelt name | `npm run typecheck` | on this machine, before step 2 and step 4 close |
| lint | risky patterns and style the team agreed on | `npm run lint` | the same |
| unit | a small piece of logic giving a wrong answer (the month's total, the order of the list) | `npm test` | the same |
| build | an app that does not compile for production | `npm run build` | the same |
| end-to-end (e2e) | a real browser clicking through the page as a user would | `npm run test:e2e` | on this machine, and again on the preview deployment before QA |
| smoke | the few paths that must never break | the e2e tests tagged `@smoke` | on production, right after a deploy; a red one rolls production back |

Setting these up by hand takes a while. Asking Claude takes a minute. Start `claude` in the product's folder and say what you want, in words:

> #### Or ask Claude
>
> ```
Set up the tests this product needs, so a tool can run each one by name:
npm run typecheck (tsc --noEmit); npm test (Vitest, with one small unit test of a
helper); npm run test:e2e (Playwright with Chromium: it starts the dev server on
$PORT, or tests E2E_BASE_URL when that is set; one test that the home page loads,
tagged @smoke). Run each command until it passes, then commit.
```

Check: run each one yourself. `npm run typecheck` prints nothing and returns; `npm test` says "1 passed"; `npm run test:e2e -- --grep @smoke` says "1 passed". Then `git push`.

Claude sets up the three kinds of test in one request, then each runs green.

## Step 8: hosting on Vercel

With hosting, every feature gets a preview: a real address where a tester checks it before it reaches users. And production gets its smoke tests after every deploy. Skip this step if your product has no hosting yet; SClaude then skips the preview and production stages and says so.

```
vercel link --yes --project sclaude-demo-expenses
```

It creates the project and links the folder to it. It may also say it could not connect the GitHub repository. That is fine: SClaude deploys through the command line itself, and a Git connection would deploy every push a second time.

Check: `cat .vercel/project.json` shows the project, and `git check-ignore .vercel` prints `.vercel`: the link stays out of git.

New Vercel projects put previews behind a Vercel sign-in. Your e2e tests would then meet a login page instead of your app. For a public app, switch it off:

```
vercel project protection disable --vercel-authentication
```

Check: `vercel project protection status` says `Vercel Authentication: Off`.

Deploy production once, so that it has an address SClaude can test after each release:

```
vercel deploy --prod
```

Check: the command ends with `Aliased https://<name>.vercel.app`. `curl -s -o /dev/null -w "%{http_code}\n" https://<name>.vercel.app` prints `200`, and the smoke test passes against it: `E2E_BASE_URL=https://<name>.vercel.app npm run test:e2e -- --grep @smoke`.

The link, the preview sign-in off, the first production deploy and the smoke test against it.

## Step 9: where the keys live

To deploy, SClaude needs your hosting's keys. Where they live decides who else can use them: a key in a file can be read by anything that runs as you, a package's install script included. SClaude offers five places. Start with the first, and move further right as your product gets real users. Our article [on protecting secrets from AI agents](https://sclaude.dev/materials/protect-secrets-from-ai-agents.html) explains the risks behind each.

Your own login

**Nothing to set up.** This is what the demo uses. After `vercel login`, SClaude deploys with your machine's Vercel login. No file holds a key.

Good for: one person, one account, a product without real users yet. Limit: a session runs as you, so it could use the same login. SClaude's rules still refuse a step's own deploy, and log any plain `vercel` call a session makes.

A secrets file

**A file of the product's tokens**, for when your machine's login is another account, or you want a separate key per service. Name it in `.sclaude/config.json`:

```
"secrets": ".secrets/env"
```

The file holds `KEY=value` lines and never goes to git:

```
VERCEL_TOKEN=…   # a token from vercel.com/account/tokens, limited to the team
```

SClaude gives these to its own deploys and rollbacks. A step's session does not get them, and a step that only reads never gets a key that can write. Limit: the file is still readable by anything that runs as you. Keep production's keys out of it where you can.

Check: `git check-ignore .secrets/env` prints the path, `ls -l .secrets/env` shows `-rw-------`, and `sclaude doctor` in the product says nothing against it.

A vault on this machine

**The keys move to a system user of their own**, behind a small program your user cannot change. SClaude asks it for an operation by name (deploy a preview, deploy production, roll back) and gets the output back, keys masked.

```
"secrets": { "vault": "<product id>", "via": "sudo" }
```

Linux or macOS only, and only where your user cannot become root without a password. SClaude refuses to set it up on WSL, with passwordless `sudo`, or for a member of the `docker` group, because there it would protect nothing. Set up with `sclaude vault init` and `sclaude vault add`; `sclaude vault status` shows it. A preview feature.

A vault host

**The same vault, on another machine.** Your computer holds no deployment key at all, only an SSH key that can do one thing: ask the vault. The choice for a team, and for WSL.

```
"secrets": { "vault": "<product id>", "via": "ssh sclaude-vault@vault.example" }
```

A call costs a network round trip. The vault host is one more machine to patch. A preview feature.

GitHub Actions

**No key on any machine you own.** The keys live in the repository's environment secrets, and a small workflow deploys. Production then deploys only what is on the main branch, reviewed and merged.

```
"secrets": { "via": "actions" }
```

Copy `sclaude/templates/sclaude-ship.yml` into `.github/workflows/`, create the `preview` and `production` environments with the secret `VERCEL_TOKEN`, and limit both to the main branch. A call takes about half a minute and uses Actions minutes. The steps are in [Setting up](https://github.com/personalautomation/SClaude/blob/main/docs/setup.md#github-actions). A preview feature.

### And the .env files?

The `.env` files are a different thing: your app's own settings, one file per environment. SClaude points each feature at the right one. In the demo they hold one public setting and are committed:

```
# .env.development and .env.production
NEXT_PUBLIC_APP_NAME="Pocket Expenses"
```

A real app adds its own here: the address of its database, a public API key. Three rules keep them safe:

- A value that would hurt in a stranger's hands (a database password, a service key) is a secret. It stays out of git: in an ignored `.env` file, or better, in one of the places above.
- `.env.local` is your machine's own. `vercel link` writes a short-lived token there. It stays ignored.
- The files are readable by you alone. The doctor says so if they are not: `chmod 600 .env.*`.

Name the files in the config, as `environments`. The production one is marked `protected`: no feature is ever pointed at it, and its `siteUrl` is where the smoke tests run after a deploy.

## Step 10: the task, as an issue

Every feature starts from a GitHub issue. Write what a user wants and why, not how to build it: the planning step turns it into a plan and checks with you first.

In the terminal

```
gh issue create --title "Add an expense and see this month's total" \
  --body "As someone watching my spending, I want to add an expense (what it was, the
amount, the day) and see this month's expenses with their total, so I know where my
money goes. The list should still be there after I reload the page in the same
browser. No accounts yet."
```

Check: `gh issue list` shows it with its number.

In the browser

On the repository's page, open **Issues → New issue**, fill in the title and the description, and press "Create".

![GitHub's new issue form with the title Add an expense and see this month's total and a two-paragraph description](https://sclaude.dev/media/guide/gh-new-issue.webp)

The same issue, written on github.com.

Check: the issue gets a number, `#1` in the demo.

The issue written from the terminal.

## Step 11: the config, and the main settings

Everything SClaude knows about your product is in one file, `.sclaude/config.json`, committed with the code. You do not write it from scratch. The first `sclaude new` in a product reads what is there, shows a proposal, and writes it on your yes:

```
sclaude new
```

In the demo it found typecheck, lint, build and e2e, and offered to make a board with the columns Backlog → In progress → In QA → Done. It missed the unit tests and does not know production's address yet. When it asks for a branch name, press `Ctrl-C`: first we finish the config.

> #### Or ask Claude
>
> Claude reads the config's schema and edits the file for you:
>
> ```
Update .sclaude/config.json (its schema is https://sclaude.dev/schema/config.json;
add the $schema line): a command unit = npm test, run in the local regression
after lint; a command smoke = npm run test:e2e -- --grep @smoke, run against prod
instead of e2e; environments: dev with env .env.development, and prod with env
.env.production, protected, siteUrl https://sclaude-demo-expenses.vercel.app.
Create both .env files with NEXT_PUBLIC_APP_NAME="Pocket Expenses" and nothing
secret. Commit the config and the two files, and push.
```

The file the demo ended with:

```
{
  "$schema": "https://sclaude.dev/schema/config.json",
  "commands": {
    "typecheck": "npm run typecheck",
    "lint": "npm run lint",
    "unit": "npm test",
    "build": "npm run build",
    "e2e": "npm run test:e2e",
    "smoke": "npm run test:e2e -- --grep @smoke"
  },
  "regression": {
    "local": ["typecheck", "lint", "unit", "build", "e2e"],
    "preview": ["e2e"],
    "prod": ["smoke"]
  },
  "environments": {
    "dev": { "env": ".env.development" },
    "prod": { "env": ".env.production", "protected": true,
              "siteUrl": "https://sclaude-demo-expenses.vercel.app" }
  },
  "board": { "columns": { "backlog": "Backlog", "progress": "In progress",
                          "qa": "In QA", "done": "Done" } }
}
```

The rest are **choices**: one word each, with a sensible default. The team's default goes in the committed file. Your own choice, set with `sclaude config set <key> <value>`, stays on your machine. The ones a newcomer meets first:

| Setting | What it decides | Values (default first) |
|---|---|---|
| `review` | where the AI review of the pull request runs | `github` (a workflow in Actions), `github-local`, `local` (on this machine, findings posted on the pull request), `off` |
| `qa` | who accepts the feature on its preview | `github` (a person moves the issue to Done), `both`, `auto`, `auto-own` |
| `merge` | who merges once QA passed | `both` (on GitHub, or a key in SClaude), `github`, `auto` |
| `ship` | whether a merge goes on to production | `ask`, `auto`, `off` |
| `previewRegression`, `prodRegression` | how much of the tests runs on the preview and on production | `full`, `smoke`, `none` |
| `demo`, `demoVoice` | a recorded video of the feature, and a voice reading its captions | `on`, `off` |
| `simplify` | a clean-up pass over the new code before you see it | `on`, `off` |

The demo has no review workflow in GitHub Actions, so its review runs on this machine:

```
sclaude config set review local
```

Check: `sclaude doctor` inside the product now has a "This project" part: the config, the regression, the board, "production answers at https://…". It also asks for `chmod 600` on the env files. Every key is explained in [the config guide](https://github.com/personalautomation/SClaude/blob/main/docs/config.md), and `sclaude config` shows them beside your values.

The config proposed, the board made, the missing parts added by asking Claude, and the doctor inside the product.

## Step 12: the plan

A plan agreed before any code is the cheapest place to change your mind. A wrong guess costs a sentence here and an afternoon later. So the first step only asks, reads and writes the plan; it cannot change a file.

```
sclaude new
```

SClaude lists the open issues; pick yours. Then it does the routine work itself, with no AI and no tokens: a branch and a separate folder for the feature (a git worktree), its own address for the app (`http://1-add-an-expense.localhost:3000`), and the issue's card moved to "In progress" on the board. Only then does it start Claude, in plan mode, on the strongest model with deep thinking (`opus / high / plan`), because a wrong plan is the most expensive mistake.

Claude reads the issue and the code, and asks what the issue leaves open. In the demo it asked six questions at once, as tabs: can an expense be edited, what about other months, which currency, where to keep the data, which of three layouts, and in what order. Each had a recommended answer, so most took one key. Then it wrote the plan, with ten acceptance criteria (AC1 to AC10): short, checkable sentences such as "the total equals the sum of the amounts listed".

You approve the plan in the session. SClaude closes the session itself and moves on.

Check: the issue on GitHub now has the plan's criteria as a checklist, and the request rewritten with your answers. `git worktree list` shows the feature's folder beside the product's.

From `sclaude new` to the approved plan: the questions in tabs, the layouts as sketches, the criteria. Waiting is cut, the rest is sped up ×2.

> #### Why this costs so little
>
> Three habits keep the bill small. Scripts do everything that needs no judgement: branches, servers, the board, tests, deploys. Each step starts a fresh session that gets only what it needs (step 2 gets the plan, not the planning chat). And each step runs on the model its work needs: the plan and the code on Opus, the pull request text and the closing status on Sonnet. The whole plan step cost $1.13.

## Step 13: the friction log, and SClaude fixing itself

Every tool trips somewhere on a new machine. Most tools leave you to find the cause. SClaude writes it down. When a step's session runs into something (a refused command, a missing tool, an unclear instruction), it adds a line to the **friction log**. After the step, a short **friction review** reads the log and decides, entry by entry: a bug in SClaude, a rule your product needs, or nothing to do.

It ran in the demo right away. The terminal refused one kind of question dialog (pictures inside the answer options), and Claude lost a round trip working around it. The friction review found the cause in SClaude's own instructions and fixed them, with a new test. It did that in a **workshop**: a separate copy of SClaude, so your installed copy stays untouched while the fix is checked.

Before anything leaves your machine, SClaude checks the fix for your product's details, runs the tests the change touches (50 of them, all green), and asks:

```
Send, reopen or drop? [1-3]
```

We chose Send. Because `alex` is not a maintainer of SClaude, the fix went out as a pull request to SClaude's repository: [#24](https://github.com/personalautomation/SClaude/pull/24). Two more friction reviews later in this feature added their fixes to the same pull request.

Check: the issue's summary comment has a table "What the friction reviews changed", with a verdict for each review. A pull request from you appears in SClaude's repository only after your Send.

The friction review after the plan: the entry read, the cause found in SClaude, the fix tested in the workshop, and Send. Sped up ×2.

## Step 14: the code, and the demo

Step 2 writes the code, but "the tests pass" is not the end. You see the feature working before you accept it. SClaude starts the feature's server and a fresh session with the plan.

In the demo, the session wrote the code with unit and end-to-end tests. It then broke its own code on purpose to see that each test notices, and fixed what did not. It opened the page in a browser and looked at it. A clean-up pass (`/simplify`) then went over the new code. Last, it recorded a **demo**: Playwright clicks through every scenario of the plan with captions on the page, and you get one link with a video per scenario.

The demo page. Play, pause where something looks wrong, point at the place with 📍, and copy the moment's link with 🔗.

To make a remark, you do not describe the screen in words. Pause the video, press 📍 and click the spot, then 🔗 copies a link to that second and that point. Paste it into the session with your remark. Our remark was "the total should stand out". The session opened the link (`demo.py at` finds the frame and the step), asked two short questions, changed the page, recorded the demo again, and asked to accept.

Check: the issue gets a comment with the demo's videos, and the session ends with a question "Accept work". Accept, and SClaude records it on the issue and moves on.

Step 2 in the terminal: the code and its tests, the demo, the remark by link, and Accept. Sped up ×3.

## Step 15: the pull request, and its review

A review by a second, independent session catches what the author's session cannot see in its own code. SClaude runs it in rounds, and it handles the routine of a review for you: posting, answering, re-checking.

First, the tests run on your machine: typecheck, lint, unit, build and e2e, 5 of 5 in 17 seconds. Then a short Sonnet session opens the pull request. Then the review: a fresh Opus session reads the change and posts each finding on the pull request. A fix session answers each one, with a commit or a reason, and a new round checks the fixes. In the demo the first round found 4 real bugs in a minute, for $0.66. One example: two open tabs overwrote each other's expenses.

The friction review after step 2, the tests on this machine, and the pull request opened. Sped up ×3.

After each round SClaude prints the review's table: rounds, cost, findings, fixed and open. It also watches for the moment a review stops paying. When most new findings sit in the last round's own fixes, it says "the fixes are feeding the review". Decide then how far this class of bug is worth chasing. Here it ran seven rounds for $3.95 in all.

Some threads are yours to decide. A fix session proposed to accept a rare blocked save rather than lose unreadable data, and asked in the terminal whether to resolve that thread. One key answered it.

Seven review rounds and four fix sessions, as a time-lapse (×8): the table grows, the open findings go to zero.

The **review map** shows the same review as a picture. Each column is a round, and each icicle below it is a finding and its fixes. Switch to "by file" to see where the bugs live, or "by thread" for one conversation. Hover over a block to read it. Open it from the feature's process map (step 18).

The review map: by fix, by file, by thread.

### Your fix to SClaude does not hold up your feature

The fix to SClaude from step 13 waited for its owner's approval for hours. The feature did not wait for it. SClaude kept the fix in its workshop and opened a pull request. The product's work went on with the copy you have. When the owner approved and merged the pull request, `sclaude update` brought the fix to the machine.

SClaude's pull request open with no review yet, while the feature's map is already at its review step.

## Step 16: the preview, and QA

Tests run on your machine, but users run the app on real hosting. A preview is a real deployment of the feature at its own address, where a tester checks it before any user sees it.

SClaude deploys the preview and runs the e2e tests against it: 1 of 1, 7 seconds. If the code changed since the last demo, it records the demo again. Then it moves the card to "In QA" and waits for a person.

The last review round clean, the tests on this machine and on the preview, and the wait for QA. Sped up ×1.5.

QA works in the issue, not in the code. Open the preview's address from the issue, try the feature, and tick each acceptance criterion that holds. When all are ticked, move the card to "Done". SClaude sees the move from its background timer and carries on.

QA in the browser: the issue's summary, the preview checked by hand, the ten criteria ticked, the card moved to Done.

> #### Or let SClaude tick them
>
> If you check the preview yourself anyway, you can skip the clicks on GitHub:
>
> ```
sclaude config set qa both
```
>
> Now, while SClaude waits for QA, pressing `a` ticks every criterion and moves the card to Done for you. A tester can still do it on GitHub as before.

## Step 17: merge, production, and the closing status

Merging and deploying are where a mistake reaches users, so SClaude asks before each one and checks after it.

```
Merge it now? [y/n] y
Ship to production? [y/n] y
```

After the merge, SClaude deploys production and runs the smoke tests against the live address. A red smoke test rolls production back by itself. Then a short Sonnet session writes the closing status into the issue: what the feature does now, in plain words, for whoever reads the issue next. The issue closes, with the labels `deployed-preview` and `deployed-prod`.

Check: the production address shows the feature, and the issue is closed with the status comment at the end.

`sclaude update` with the merged fix, QA accepted, merge, production deployed and smoke-tested, the closing status. Sped up ×2.

![Pocket Expenses in production: the form to add an expense, December 2026 with a large total, and the list](https://sclaude.dev/media/guide/prod.webp)

The feature in production.

## Step 18: the whole story on one map

When something went slowly or cost too much, you want to see where. Every feature has a process map: the steps as a diagram, with where the feature stands now. Turn on "your input", "Claude's cost" and "time in the step", and each block shows its numbers. Press ▶ and the map plays the feature's history, place by place.

```
http://localhost:3000/__sclaude/flow?f=1-add-an-expense
```

The feature's map with input, cost and time on, its history played at ×16.

What this feature cost, by step, at the prices Claude Code reports (on a Pro or Max subscription it comes out of your plan's limits instead):

| Step | Model | Cost |
|---|---|---|
| 1 · plan | Opus, high | $1.13 |
| 2 · code, tests and demo | Opus | $4.91 |
| 3 · pull request | Sonnet | $0.34 |
| 4 · review: 7 rounds | Opus, medium | $3.95 |
| 4 · review: 4 fix sessions | Opus | $6.74 |
| demo recorded again | Opus | $0.75 |
| 6 · closing status | Sonnet | $0.19 |
| **the feature** |  | **$18.01** |
| friction reviews (fixes to SClaude itself) | Opus, medium | $7.32 |
| 7 · retrospective, and what it then fixed | Opus, medium | $15.81 |

The review was the biggest item, and the retrospective below says how to make it smaller next time.

## Step 19: the retrospective, and what to do with it

A team gets better by looking back at what went wrong, while the details are fresh. The last step does that for you. A session reads the whole feature (the terminal, every session, the review, the friction log) and writes a report in four parts: what was missed, what you could do better, what SClaude could do better, and settings that would make you faster.

The retrospective's report, as it came.

Ours was useful and not flattering:

- **Missed:** eight review findings were never posted, two of them important. One example: the page crashes when the browser blocks site data. The demo on the issue was older than the review's changes.
- **You:** the review ran four rounds on its own fixes. Decide the scope when "the fixes are feeding the review" first appears, not three rounds later.
- **SClaude:** seven gaps, each with its file and function, such as a push that failed when its branch had moved on GitHub.
- **Settings:** `qa both` (step 16).

The report is not the end. The session stays open and asks what to act on. Answer it in plain words. We asked for three things: record the demo again, file the missed findings as the next issue, and fix SClaude. Digging in, the session corrected its own report: the review had not dropped the findings. SClaude had asked the review for important findings only. It fixed that and the push, tested and reviewed the change, and sent it as [a second pull request](https://github.com/personalautomation/SClaude/pull/25). The missed findings became issue #3, the next feature.

Acting on the retrospective: the plan, the demo recorded again, the issue filed, the fix to SClaude sent, and the clean-up. Sped up ×4.

Close the session with `/exit`. SClaude then offers the clean-up: the feature's folder and branch go, and its record stays.

Check: `git worktree list` no longer shows the feature, and the board shows the card in Done.

## When something stops you

The demo ran on a plain cloud machine, not on WSL, and met a few things a newcomer may meet too. Each message names its fix.

- **"No usable sandbox" from the browser** (Ubuntu 23.10 and later, not WSL). Ubuntu limits what an app may do without a security profile. `chrome-debug` prints a ready profile and the command that loads it.
- **The demo cannot cut a frame from a moment link.** Install `ffmpeg`: it is in step 1's list.
- **Your e2e tests open the wrong address** when a session runs them. SClaude gives the feature's address as `E2E_LOCAL_URL`; let `playwright.config` read it beside `E2E_BASE_URL`.
- **Anything else:** under every error SClaude prints a `what to do:` line with a link to its entry on [the help page](https://sclaude.dev/help/).
