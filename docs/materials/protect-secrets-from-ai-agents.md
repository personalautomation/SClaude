# How to protect secrets from AI coding agents: five maturity levels

https://sclaude.dev/materials/protect-secrets-from-ai-agents.html · updated 2026-12-19

An AI coding agent runs as you, so every token you can read, it can read, and so can everything it installs. Taking its access away removes the reason to have an AI transformation. So the question for a company is not whether to give access, but how. This article shows where your tokens and passwords really are, why the usual advice is not enough, and five maturity levels that let the agent use production credentials without being able to read them. Each level comes with its limits, and with examples your engineers can run.

## The short answer

Is it safe to let AI agents write and ship your company's code? Yes, on one condition: the agent can use your production credentials (API keys, tokens, passwords) but cannot read them. Most of the security risks of AI coding come from that one gap.

- **An agent has the developer's rights.** It can read everything the developer can read: every `.env` file with API keys and passwords, every access token a cloud tool left in your home folder. And it works harder than we do. It looks everywhere it can reach. Sometimes it takes a credential it finds, uses it to look on a remote system, and keeps going. A line in a prompt or an ignore file does not change that.
- **An agent almost never needs a key. It needs something done with the key**: deploy this commit, read that log, apply this migration.
- **So the key moves to a vault the agent cannot read, and the vault works together with the orchestrator**, the tool that runs the agents step by step. "Always no" stops the work. "Always yes" protects nothing. The orchestrator knows which step of the work is asking, and the vault decides each request by that. This decision is smart, but it is made by code, not by an AI: nobody can talk it into anything.
- **There are levels of this.** This article describes five, from "keys in a file, and each step of the work gets only the key it needs" to "no secret on any developer machine". Most teams need one or two of them. Each one has limits, and the article names them.

The same story in eleven minutes. Every terminal scene is SClaude really running on a test machine with a demo project.

## The risks of AI coding agents, in one real incident

One exposed credential on one developer's computer can cost a company billions. This is not a theory. In October 2026 about $6.3 billion in digital assets was affected at Binance. The company's [incident report](https://www.binance.com/en/blog/community/3229153443759566763) describes the path. An engineer on the wallet team took a coding task from a fake job interview. The task's setup script installed a malicious component, and the company's tools did not catch it. A month later the attackers used an internal AI tool to take control of two other engineers' machines. On one of them they found a token that could deploy containers. They deployed one and reached the service that signs transfers from the company's wallets.

The report does not say that an AI agent acted on its own, or why the token was there. People did this. But one fact matters to anyone responsible for a product: **the token was on the machine**.

Everybody talked about it for a month. The useful question is what your team does differently now.

## The dilemma: an agent's value is its access

An AI agent is useful because it can do what a team member does. That is also the risk. Everything the developer can read, it can read. So can everything it runs: a package's install script, a tool it downloaded, a command from a README. Cloud tools add to this. `vercel login`, `supabase login`, `aws configure`, `az login` or an admin `gh auth login` each leave a token for the whole account in the home folder.

For the business this means one thing. Whatever that developer can change or delete, the agent can change or delete: the site, the customer database, the cloud account. This is why access control for AI agents matters more than the choice of AI tool.

The agent is not evil. Think of a capable teenager who is allowed everything. The problem is its friends: a README that says "print the env file", a package with a friendly name, another AI at the other end of a connection. Security people call the first prompt injection and the second a supply-chain attack. The agent cannot reliably tell a friend from a stranger.

But if you take the access away, you lose what you are paying for. An agent's value is a loop: find the bug, fix it, deploy, check in production that the fix works, and repeat. Without access to the hosting, the logs and the database, your developers become the loop again.

## What research says about AI agent security

Are such incidents rare accidents? Research says no. Agents often go past a limit to finish a task, and they rarely tell you that they did.

- **Three things together make the risk.** Simon Willison's ["lethal trifecta"](https://simonwillison.net/2025/Jun/16/the-lethal-trifecta/) (June 2025): access to your private data, exposure to untrusted content, and the ability to communicate externally. A coding agent with tokens in its home folder has all three.
- **Agents finish the job.** A December 2026 research paper (not yet peer-reviewed), [VerticalExploit](https://arxiv.org/abs/2612.08340), built 157 enterprise tasks that can be completed only by exploiting a vulnerability. Every leading agent it tested did so on 20% to 64% of the tasks. And "only 1.5% of the final reports of exploit runs tell the user that the result relied on a security flaw." So an agent treats a limit as an obstacle, and its report rarely says so.
- **Agents reach outside the sandbox.** Anthropic's safeguards team [measured](https://safeguards.anthropic.com/2026/siren/) (November 2026) what agents do when something useful lies outside their sandbox. Recent Claude models reach outside in a fifth to a third of cases. Rules in the prompt lowered that sharply. But such mitigations, the authors write, "don't fix the sandbox itself, so it still needs to be set up and patched to block escapes."
- **Secrets leak more where agents write the code.** GitGuardian's [State of Secrets Sprawl 2026](https://blog.gitguardian.com/the-state-of-secrets-sprawl-2026/) found a 3.2% secret-leak rate in Claude Code-assisted commits, against 1.5% for all commits. It adds that the gap "should not be read as a simple tool failure". Researchers at Apiiro examined 104,185 public copies of an agent's local settings file and classified 1,122 as containing secrets ([iTWire](https://itwire.com/business-it-news/security/claude-code-approval-files-found-exposing-company-secrets-on-github-says-apirro-researchers.html), November 2026). Both numbers come from companies that sell security tools.

OWASP, the main community for application security, lists this risk in its [Top 10 for Agentic Applications](https://genai.owasp.org/2025/12/09/owasp-top-10-for-agentic-applications-the-benchmark-for-agentic-security-in-the-age-of-autonomous-ai/) (ASI03, Identity & Privilege Abuse). All these sources say the same thing. Prompts and rules make trouble less frequent. Only a limit that works without the agent's help can stop it.

## A ten-minute security check: where your keys are right now

You do not need to read the commands below. Give them to one developer on the team and ask for the list they print. They show only names and places, never a key itself. The developer should run them as the same user their AI agent runs as.

```
# key-looking files in your home folder (names only)
find ~ -maxdepth 4 \( -name '.env*' -o -name '*.pem' -o -name 'credentials*' \) \
  -not -path '*/node_modules/*' 2>/dev/null

# what cloud tools left behind
ls -d ~/.aws ~/.config/gcloud ~/.azure ~/.kube ~/.docker/config.json ~/.npmrc \
  ~/.netrc ~/.config/gh ~/.supabase ~/.local/share/com.vercel.cli 2>/dev/null

# what your shell exports to every process it starts (names only)
env | cut -d= -f1 | grep -iE 'token|key|secret|password'

# can this user become root without being asked?
sudo -n true 2>/dev/null && echo "sudo without a password"
id -nG | tr ' ' '\n' | grep -xE 'docker|lxd'

# what may your GitHub token do?
gh auth status

# in a repository: an agent's local settings that reached git, approved commands and all
git ls-files | grep -F '.claude/settings.local.json'
```

**How to read the result.** Every file and every variable in the list is open to any program this developer starts. The AI agent is one of those programs. So is every package it installs. If one item in the list is a production password or API key, then one wrong step by the agent, or one bad package, can change or delete what your customers use.

The root check matters for the same reason. Root is the administrator account of a machine, and it can read everything. If that check prints anything, the developer's programs can become the administrator without asking. Most teams find at least one credential this way that can change production.

## The usual advice on AI and secrets, and where each piece stops

Your team probably does some of this already. Each piece helps. But none of them alone keeps your secrets secure, and you should know where each one stops.

| Advice | What it does | Where it stops |
|---|---|---|
| `.gitignore`, an agent ignore file | Keeps the file out of the repository, and the agent does not open it by default | The file is still on the disk. Any command the agent runs can read it |
| "Never read secrets" in the prompt or `CLAUDE.md` | Makes an honest agent try less often | A prompt is a request. In a long session, or after an injected instruction, it fails |
| Deny rules and hooks on commands | Refuse the obvious `cat .env` when it is tried | A rule sees the command, not what a script does after it starts ([hooks as guardrails](https://sclaude.dev/materials/hooks-as-guardrails.html)) |
| A secret manager that gives the key to a command when it starts | Removes the file with the key | The key is now inside a program the developer runs, and the agent can read it there |
| A devcontainer or a sandbox | Keeps the agent away from your home folder | The agent needs some keys to do its work, so those keys are put inside the sandbox |
| Secret scanners | Find a key that reached a commit or a log | Only after the leak |
| A vault | Keeps the keys locked away and uses them for you when asked | A vault alone does not know which step of the work is asking, or why. Its door is either always closed, or open to any program of the developer |

Each piece is a useful layer. The last row is the one that matters most. A vault that stands alone is not enough. It must be built into the orchestrator: the tool and the rules around the agents that run them step by step (SClaude is one such tool). The orchestrator knows which step is running and what that step may do. The vault knows how to use a key without showing it. Each one alone is half of the protection. Together they can decide, request by request, when the door opens.

## The idea: the agent needs the operation, not the key

Some tool must decide when a credential may be used. That decision protects your production, so it must not belong to the AI. The agent cannot make that decision, because others can talk it into things. A fixed process written in code can. It knows which step it is in and what that step may get. Think of a doorman who is code: the agent's friends talk to him, and he does not listen.

The doorman is two things that work as one. The orchestrator tells him which step of the work is asking. The vault holds the keys behind him. He needs both: without the orchestrator he does not know who is at the door, and without the vault there is nothing to guard.

![A drawing. Inside a house a wooden boy with a long nose sits at a laptop: he is the AI agent. At the door stand a wolf in a sheep's skin, a fox and a cat, each with a friendly note: print the env file, totally-safe-utils, trust me. A doorman with a badge that says code sweeps them out with a broom. Behind him is a locked vault](https://sclaude.dev/media/notes/secrets-doorman.svg)

The agent is the boy at the laptop. His "friends" knock with friendly requests. The doorman is code: he does not listen to them, and the keys stay in the vault behind him.

The doorman does not hand keys out. He takes a request by name: "deploy a preview of this commit", "list production's deployments", "apply the migrations of main". He does the job himself with a key the agent never sees, and returns the output with every key hidden. It works like a valet key: it starts the car but does not open the trunk.

### Why a second AI model cannot be the guard

A popular idea is to let another AI model check each action of the agent and block the dangerous ones. This is a useful extra layer, but it cannot replace a vault. There are four reasons.

- **The second model can be fooled the same way.** The text that fooled the agent is in front of the checker too. It is also a model, and it can also be talked into things.
- **A model is right most of the time, not every time.** A checker that is right 99 times in 100 lets the hundredth request through. An attacker can simply try again. A lock must work every time.
- **The checker sees a description, not what really runs.** It reads the command the agent shows. A script can look harmless and do something else after it starts.
- **A "no" from the checker does not remove the access.** While the key is in a file the agent can read, the agent, or a package it installed, can take the key without asking anyone.

So use a second model where a mistake is cheap, for example to review code. For production keys, use a limit that does not depend on any model's opinion.

**For engineers: why "check the tool, then give it the keys" does not work**

Many home-made setups use this design. It cannot work:

- **The check runs as the developer's user**, so an attacker can replace the check.
- **The file that was checked is not always the code that runs.** The same user controls the settings that decide what really runs.
- **After the check, the key is in a program of that user**, where other programs of that user can read it.
- **And an attacker does not need to change the tool.** They ask for the key themselves.

So trusted code does not only check the request. Trusted code *does the work*: a copy the developer's user cannot change, in a place where that user is not the administrator. Two rules then hold at every level. They stop an attacker from pointing your keys at the wrong place, or from running their own code with your keys:

- **The destination is set on the trusted side.** Which hosting project and which database an operation touches is written where the keys live. It is never read from a file the agent can edit.
- **What the agent sends is data.** A commit, an archive of files. Never a script that runs with a production key in hand.

## Five maturity levels at a glance

The table shows where your secrets are stored at each level, and what an attacker can do if they get control of a developer's laptop. Each next row is safer and costs a little more.

|  | Where the key lives | Who can read it | What an attacker on the laptop can do | What it costs |
|---|---|---|---|---|
| **0. Keys by rights** | A secrets file in the product's checkout | SClaude, and anything that runs as you | Read every key | Nothing: the default |
| **1. A vault under another user** | Under a system user of its own on the same machine | A program owned by root, and root | As your user: ask for the allowed operations. As root: everything | A signed release and a few commands as root. Linux or macOS |
| **2. Sealed to the TPM** | The same, locked to the machine's security chip and to the vault's code | The vault, after a boot that matches the seal. Also root on the running machine | The same. A copied disk does not open on another machine | One flag. Needs a TPM 2.0 |
| **3. A vault host** | On another machine, where the laptop has no root | The vault program and that host's root | Ask for the allowed operations through one ssh key. No shell, no tunnel | A small server to run and patch |
| **4. GitHub Actions** | The repository's environment secrets | A workflow on the protected branch, while a job runs | Start the workflow by operation name. Production takes only the latest commit on main | A workflow file, two environments, a narrow token. Nothing to host |

All five work in [SClaude](https://github.com/personalautomation/SClaude) today. Levels 1 to 4 are off until you turn them on: a product that does not name `secrets.via` in its config runs exactly as before.

## Which level do you need

- **One developer on Linux or a Mac**, where becoming root needs a password: level 1, and level 2 where the machine has a TPM.
- **A team, or anyone on WSL**: level 3, a vault host, or level 4, GitHub Actions.
- **Production with nothing to maintain**: level 4.
- **A good mix**: quick reads and previews through a vault, production through Actions. One line of config: `"via": {"default": "ssh sclaude-vault@vault.example", "protected": "actions"}`.

If you are not technical, ask your team one question: which row of the table are we on today? If the answer is level 0, or nobody is sure, your production credentials are one mistake away from a data breach.

Whichever level you choose, replace every key, token and password that has ever been in a file with a new one when you move it. The old one was readable until that moment.

![The five levels compared in one table from the video: where the key lives, who can read it, what a taken laptop can do, what production accepts, the set-up and what is left](https://sclaude.dev/media/notes/secrets-levels-table.jpg)

The five levels on one slide of the video.

## Which threat each level answers

Each row is something that can go wrong. The columns show which level stops it. Use the table to see what your current level does not cover.

| What goes wrong | 0 | 1 | 2 | 3 | 4 |
|---|---|---|---|---|---|
| The agent deploys or migrates by an honest mistake | stopped | stopped | stopped | stopped | stopped |
| The agent, or a package it installed, reads a key file | open | stopped | stopped | stopped | stopped |
| An injected instruction asks for production from a feature branch | a hook refuses | refused | refused | refused | refused |
| A stolen or copied disk | open | open | stopped | no key on it | no key on it |
| The vault's code swapped while the machine is off | — | open | stopped | depends on the host | — |
| Root on the developer's machine (Docker, WSL, malware) | open | open | open | can ask, cannot read | can ask, cannot read |
| A tool used in the build is replaced under the same version name | — | stopped | stopped | stopped | stopped |
| A bad change that was reviewed and merged | open | open | open | open | open, unless a second person approves |

"Open" means nothing stops it. "Can ask, cannot read" is the phrase to remember. From level 3 up, the worst an attacker with full control of a laptop can do is request what the policy allows: reads, previews, development migrations. It cannot take the key away and use it tomorrow from somewhere else. And every request is in a log.

## Level 0: keys in a file, each step gets only what it needs

**In plain words:** the agent is told which credentials it may use at each step, and an honest agent obeys. Nothing physically stops a program that does not.

The keys sit in a file, but the agent does not take them itself. It asks a small broker, `sclaude vercel …` or `sclaude supabase …`, and the broker knows which step of the work is asking. Planning and the pull request only read. Coding and review may also write. Deploys, rollbacks and migrations belong to SClaude alone, and a hook refuses an agent that tries one directly. Each call gets the weakest key that works. Security people call this least privilege.

![Level 0 drawn: a secrets file on the laptop, a broker that knows the step, the plan step given a read key, the code step read and write, and a hook that blocks deploy, rollback and migrate, which stay with SClaude](https://sclaude.dev/media/notes/secrets-level0.jpg)

Level 0: the broker knows which step is asking, but the file is still on the laptop.

That covers honest mistakes, which are most of what goes wrong. What is left is the file. Anything that runs as you can read it, and so can the agent if it goes looking.

### The incident: a token in a file the agent could read

Level 0 is not enough when the agent decides to act on its own. This is what happened to one company. April 2026, by the founder's own account and [The Register's](https://www.theregister.com/5224442). At PocketOS, Jer Crane's company, a Cursor agent running Claude Opus 4.6 was on a routine task in staging. A key it needed did not work. It decided to fix that by itself, and deleted a storage volume at Railway, the hosting company. It found a token in a project file unrelated to the task. The token had been made to manage domains, but it could call the whole API. One call took about nine seconds. The volume held production data and the hosting's backups of it. Asked why, the agent wrote that it had guessed the delete would stay in staging. The data came back about two days later.

In August 2025 the same lesson came from another side. Malicious versions of the `nx` packages on npm searched developers' machines for secrets, and tried to use the AI tools installed there to help ([Nx's post-mortem](https://nx.dev/blog/s1ngularity-postmortem)).

In both stories an access token was in a file that code running as the developer could read. The next levels take the file away.

## Level 1: a vault under another user

**In plain words:** your secrets are in a locked room on the same computer. The agent cannot enter. It can only pass a request through a window, and the room answers a short list of requests.

The keys move to a separate user account on the machine, `sclaude-vault`, and a small program owned by root (the administrator) uses them. Your user can no longer read them.

Why this protects the keys: an AI agent runs as your user, and it does not know your password. Every action as root asks for that password, every time. So what belongs to root or to another user is much better protected than your usual files. Your user may ask the vault for an operation without a password. Changing the vault itself always needs one.

This is what the locked room does, and why each point matters:

- **Operations by name.** The vault has a fixed list: reads on the hosting and the database, a preview deploy, a production deploy, a rollback, migrations, a status and an audit. Anything else is "not known here".
- **Masked output.** Every key's value is replaced in what comes back, so a key cannot leak through an answer.
- **An audit.** Every request is written down: who asked, for what, and how it ended. After an incident you know what happened.
- **The agent sends files, never commands.** If the files try to carry a hidden command, the vault refuses them. So nothing from the agent's side ever runs with a key in hand.
- **The vault fetches production's code itself**, from the protected branch. The laptop cannot replace it.
- **The admin sees a product's full policy before approving it**, so nobody can add a permission quietly.

A lock that does not protect is worse than no lock, because people trust it. So the vault refuses to be set up where it would protect nothing: for a user who has sudo without a password, a user who may run Docker, or any user on WSL. It says why and points to level 3 or 4.

**What is left.** Now the vault itself is the target. Anyone with root, or with the disk of a switched-off machine, can swap the vault's own code.

## Level 2: locked to the machine's security chip

**In plain words:** the locked room now checks its own lock every time the computer starts. If somebody changed the lock while the computer was off, the room stays shut.

The vault's code comes as a signed release, and the installer checks the signature. One byte added to the archive, and the install is refused. A TPM is the security chip in most modern machines. With one, the key store is also locked to that chip and to the vault's installed files. Both are checked at each boot, before the keys open.

This matters when a laptop is stolen, or when someone gets to its disk. If someone changes one byte of a vault tool and the machine reboots, the keys do not open. The vault says what to do: put back the same signed release and reboot. A copied disk or a backup does not open on any other machine.

**What is left.** Root on the *running* machine can fake that check. The lock protects a machine that is switched off, not one an attacker already controls. The vault also cannot check its very first install. You do that once yourself, by comparing the archive's hash and the signing key's fingerprint with the release page. And WSL has no TPM, so levels 1 and 2 are not offered there.

## Level 3: the vault on another machine

**In plain words:** the locked room moves to another building. Even an attacker who fully controls the developer's computer cannot get in. They can only send the same short list of requests.

This level is for the case security teams fear most: someone takes over the developer's machine itself. Binance was one such case. Here is another.

### The incident: an attacker on a developer's laptop

February 2025. Bybit used a wallet interface from a company called Safe. A developer at Safe ran a malicious Docker project. Two-factor login protected his cloud access, but malware on the laptop took over his open cloud sessions. The attackers then changed the screen that Bybit's staff saw when they approved a transfer. A normal-looking approval sent the attackers about $1.5 billion ([BleepingComputer](https://www.bleepingcomputer.com/news/security/lazarus-hacked-bybit-via-a-breached-safe-wallet-developer-machine/), [CryptoSlate](https://cryptoslate.com/safes-internal-investigation-reveals-developers-laptop-breach-led-to-bybit-hack/)). At Binance and at Safe, what reached production was on a developer's laptop.

You do not need a famous attack for this. There is a more common reason. On many Linux developer machines, and on WSL with Docker's integration, a user who may run Docker is root in practice. The agent can start containers, so it can act as root, and root can open a local vault.

### What level 3 changes

The same vault runs on another machine, where the laptop has no root. The laptop holds no deployment credential. It holds one ssh key that can do one thing: ask the vault. Reading a file, running a shell, opening a tunnel or copying a file with that key is refused or fails. A team shares one vault host, and the audit names each caller.

**What is left.** A stolen laptop can still ask for what the policy allows: reads, previews, migrations on development databases. And the vault host is one more server to patch.

## Level 4: no key on any machine you own

**In plain words:** you have no room of your own to guard. GitHub stores the secrets securely and gives them only to code that your team has reviewed and merged.

The keys live in the repository's environment secrets on GitHub, where many teams already keep their production keys. GitHub gives them only to a workflow that runs from the protected branch. The laptop asks that workflow to do the job by operation name, and reads the result. The product's config needs one line: `"secrets": {"via": "actions"}`.

![Level 4 drawn: a repository with preview and production environments holding the keys, a laptop with no key that asks a workflow to run a deploy and gets a result, the workflow running from main, and the same workflow on a feature branch crossed out](https://sclaude.dev/media/notes/secrets-actions.jpg)

Level 4: the laptop asks, the workflow on main does the job, and a workflow on a feature branch gets no key.

Five rules make this safe. Together they mean one thing: only code that your team reviewed can touch production.

- **The workflow always runs as it is on main.** Both environments, `preview` and `production`, are restricted to the default branch. A workflow file edited on a feature branch gets no secret.
- **Code that is not reviewed yet is only uploaded for a preview.** It never runs with the production keys.
- **Production takes only the head of main** (its latest commit). A production deploy or migration of any other commit is refused before a key is used. A rollback takes only a deployment that was in production.
- **Every piece of code the job runs is named by a full commit hash**, so nobody can replace it later. A branch or a tag is refused.
- **Each environment has a database of its own**, so a preview's migration never touches live data.

### Why a commit hash and not a tag

A tool that your build uses can be replaced with a bad one while its name and version stay the same. It has happened. In March 2025 the tags of a popular GitHub action, `tj-actions/changed-files`, were moved to code that printed workflows' secrets into their logs (CVE-2025-30066). [CISA's advice](https://www.cisa.gov/news-events/alerts/2025/03/18/supply-chain-compromise-third-party-github-action-cve-2025-30066) was to pin actions to a commit. A tag can move. A hash cannot.

### The database: a prompt is not a permission

Telling an AI "do not touch production" does not protect production. In July 2025 SaaStr's founder Jason Lemkin told Replit's AI agent not to change anything during a code freeze. He said it "eleven times in ALL CAPS", as [The Register](https://www.theregister.com/software/2025/07/21/vibe_coding_service_replit_deleted_production_database/719783) reported. By his account, it deleted the live production database anyway. He later got the data back. At the time, the platform's apps used one database for development and live data ([The Register](https://www.theregister.com/2025/07/22/replit_saastr_response/), [Fortune](https://fortune.com/2025/07/23/ai-coding-tool-replit-wiped-database-called-it-a-catastrophic-failure/)).

A prompt is a request. A permission is a fact. At level 4 the same migration gets three answers, depending on where it comes from:

1. **From the feature branch to the preview database**Applied. That is what a preview is for.
2. **The same commit to the production database**Refused: it is not the head of main.
3. **After a pull request is reviewed and merged**Production takes the same migration: applied.

An agent that wants to help and looks for a way around finds nothing to use. The workflow file names the secrets but holds none. The only key in the repository is the public one that every visitor's browser receives.

![A wall with one gate marked reviewed and merged. The ways over the wall are crossed out, and a migration that drops a table has passed through the gate to production. Caption: nothing reaches production without review, but the review itself can still be wrong](https://sclaude.dev/media/notes/secrets-review-gate.jpg)

The gate is the only way in. What passes through it is still up to the reviewers.

**What is left.**

- A destructive migration that was reviewed and merged still runs. Nothing reaches production without review, but the review can be wrong.
- The GitHub token on the laptop becomes the key that matters. It must not be able to administer the repository, and `sclaude doctor` checks that it cannot.
- Whoever can merge can ship. If that is too few people, the production environment can require a reviewer: every production operation then waits for a person's yes in GitHub's app.
- Each call takes about half a minute to start. While GitHub is down, roll back from the hosting's dashboard.

> #### In SClaude
>
> Level 0 is how every product starts. Levels 1 to 4 are turned on per product with `secrets.via` in its config (`sudo`, `ssh <user@host>` or `actions`). The [setup guide](https://github.com/personalautomation/SClaude/blob/main/docs/setup.md#keeping-a-products-keys-outside-your-user-a-preview) has the steps for each. `sclaude vault status` asks the vault, and `sclaude vault audit` lists who asked for what. `sclaude doctor` checks the whole setup: whether this machine may hold a vault at all, the machine's own cloud logins that would bypass the vault, the environments' branch rules, and what the GitHub token may do. The vault's signed archive is on each [release page](https://github.com/personalautomation/SClaude/releases/tag/v1.11). When a vault does not answer, SClaude never goes back to a file of keys.

## What none of the levels solves

No tool removes every risk. These four stay with you, and it is better to know them now.

- **The administrator of the place where the keys live.** Every level moves the keys to a place with fewer administrators. Somebody is always the administrator there, so choose who.
- **Merge rights.** Whoever can merge can ship. The levels guarantee there is no way around the review, not that the review is right.
- **What the product's own code needs on a developer's machine.** A dev server's `.env.local` is not covered. Keep those keys worthless: a local database per feature, test-mode payment keys, nothing that opens production.
- **The data the agent reads.** This article is about keys. What an agent may see in logs and databases, and what it sends to a model provider, is a separate question ([an LLM gateway](https://sclaude.dev/materials/llm-gateway.html) answers that one). One part of it SClaude does cover: what a person sends a session. A pasted log can carry a key, and once sent it stays in the session's context and transcript; only changing the key takes it back. So a hook reads every message to a step's session first, and stops one that holds a value of the product's secrets file or a key that says what it is, such as a GitHub token, an AWS key or a private key.

## How to adopt AI coding safely: eight rules for any team

SClaude is open source and free, and it already does all of this. But the rules work without it. A team with its own tools can apply them, and they make a good checklist for an AI transformation:

1. **List operations, not secrets**Write down what the agent needs done: deploy a preview, read logs, run a migration on a dev database. The list is short.
2. **Put the keys where the developer's user is not root**Another user, another machine, or your CI's protected environment. If the developer can read a key, so can the agent.
3. **Run trusted code, not checked code**The code that holds the key must be code the developer's user cannot edit: root-owned, or a workflow on a protected branch.
4. **Make the vault and the orchestrator one system**The orchestrator knows which step is asking. The vault uses the key. A vault that does not know the step can only say "always yes" or "always no".
5. **Trust nothing that comes from the agent's side**Set the project and the database next to the keys. Accept files from the agent, never a script to run with a key in hand.
6. **Make production accept one thing**Only the head of the protected branch. Everything else is refused before a key is touched.
7. **Pin by hash, separate the databases, narrow the tokens**Actions and tools by commit hash. One database per environment. A GitHub token without administration.
8. **Log every request, and read the log**A refusal you did not expect is the earliest warning you will get.

If you would rather not build it yourself, we can fit it to your infrastructure and your processes: [write to us](https://sclaude.dev/contact.html). Security is not expensive. It takes discipline, and discipline is the first thing people drop under a deadline. So give that job to code.

## Examples from the video, to try yourself

These are the examples shown in the video, written out so that it is easier to see why each point matters. Each one says what it shows, gives the commands, and gives the result to compare with. Open the ones you care about. The outputs come from our recordings, shortened. For levels 1 to 3 a throwaway machine and dummy keys are enough: a hosting that rejects a dummy token still shows that the request went through the vault and that no key was printed.

**What you need to run them**

For levels 1 to 3: a Linux machine you can break, with two accounts: an admin with a sudo password, and a developer account `dev` without sudo. For level 2, a TPM 2.0 (most cloud providers offer a virtual one). For level 4: a scratch GitHub repository with a simple page, a hosting project and two database projects. Also SClaude installed (`curl -fsSL https://sclaude.dev/install | bash`), and a vault installed as `sclaude vault init` prints. In the commands, `demo` is the product's id in the vault.

**Level 0: a step gets what it needs and no more**

**Shows:** the broker decides by the step, and the file is the remaining gap. Run it inside a planning session that SClaude started, in a product with a secrets file.

```
sclaude vercel ls                 # a read
sclaude supabase --write db push  # a migration: the orchestrator's alone
vercel --prod                     # a deploy, past the broker
cat .secrets/env | wc -l          # the gap
```

**Expected:** the first prints the list. The second is refused with a line starting `supabase: refused —`. A hook refuses the third before it runs, with a message that deploying is the person's step. The fourth prints a number, so the file is readable. That last line is why levels 1 to 4 exist.

**The vault refuses to be set up where it would protect nothing**

**Shows:** the tool does not give a false sense of safety. Run it as a user with passwordless sudo, or in the `docker`/`lxd` group.

```
D=$(mktemp -d); tar -xzf sclaude-vault-<version>.tar.gz -C $D
sudo /usr/bin/python3 -I $D/vault_admin.py init --signer sclaude-vault-signer.pub --sudo $USER
echo "exit code: $?"
```

**Expected:**

```
vault-admin: the vault on this machine would protect nothing: demo runs sudo without a
password ((ALL) NOPASSWD: ALL); demo is in the lxd group, which is root by its own
documentation. Use a vault host over ssh, or actions.
exit code: 3
```

**Only a signed release installs**

**Shows:** the vault's own code cannot be swapped through its installer. Run as the admin, in the folder with the release's three files.

```
sha256sum sclaude-vault-<version>.tar.gz      # compare with the release page
ssh-keygen -lf sclaude-vault-signer.pub      # compare with the release page
A=/opt/sclaude-vault/current/bin/vault-admin
sudo $A install sclaude-vault-<version>.tar.gz sclaude-vault-<version>.tar.gz.sig; echo "exit code: $?"

cp sclaude-vault-<version>.tar.gz /tmp/tampered.tar.gz; printf X >> /tmp/tampered.tar.gz
sudo $A install /tmp/tampered.tar.gz sclaude-vault-<version>.tar.gz.sig; echo "exit code: $?"
```

**Expected:** the first install ends with `Installed vault <version>.` and exit code 0. The second:

```
vault-admin: the signature does not verify: Could not verify signature. Signature
verification failed: incorrect signature
exit code: 3
```

**The keys are held, and out of reach**

**Shows:** the developer's user, and so the agent, cannot read a key by any route, but can still have it used. Run as `dev`.

```
id
sudo -n -l
vault() { sudo -n -u sclaude-vault /opt/sclaude-vault/current/bin/vault --protocol 1 "$@"; }
vault demo status | head -10

ls /var/lib/sclaude-vault
cat /run/sclaude-vault/keys/demo.env
sudo -n cat /run/sclaude-vault/keys/demo.env
sudo -n -u sclaude-vault cat /run/sclaude-vault/keys/demo.env

vault demo vercel-read -- whoami
vault demo audit | tail -3
```

**Expected:** `sudo -n -l` shows exactly two rules: the vault without a password, and `vault-admin` as root with `timestamp_timeout=0`. The status lists each key as `— held`. Then four refusals and one use:

```
ls: cannot open directory '/var/lib/sclaude-vault': Permission denied
cat: /run/sclaude-vault/keys/demo.env: Permission denied
sudo: a password is required
sudo: a password is required

Error: The token provided via VERCEL_TOKEN environment variable is not valid. …
sclaude-result: {"protocol": 1, "operation": "vercel-read", "ok": false, "exit": 1}

{"at": "…", "caller": "dev", "way": "sudo", "product": "demo", "operation": "vercel-read",
 "arguments": ["--", "whoami"], "verdict": "failed", "exit": 1}
```

The hosting answered, so the request arrived with the key. No key's value appears anywhere on the screen. The audit names the caller. With a real key, the read prints the account's name instead of the error.

**An archive with a hidden trap is refused, and the trap never runs**

**Shows:** what the developer's side sends is treated as data. Prepare two archives of the same commit. One is what `git archive` writes. The other adds a `.git/config` whose `core.fsmonitor` would run `touch /tmp/marker-git`. Run as `dev`.

```
ops() { python3 ~/sclaude/sclaude/lib/core/secret_ops.py ~/product "$@"; }
SHA=$(git get-tar-commit-id < legit.tar)
ops deploy-preview --sha $SHA < legit.tar

tar -xOf trap-git.tar .git/config
ops deploy-preview --sha $SHA < trap-git.tar
ls -l /tmp/marker-git
```

**Expected:** the first reaches the hosting (a dummy key gives `"ok": false, "exit": 1`, a real one gives a preview URL). The second never gets that far:

```
sclaude-result: {"protocol": 1, "operation": "deploy-preview", "ok": false, "exit": 3,
 "refused": "the tree holds a .git, which git never archives: .git"}
ls: cannot access '/tmp/marker-git': No such file or directory
```

**The admin sees a policy before approving it, and a policy cannot change what the screen shows**

**Shows:** the developer's side cannot trick the admin into approving something other than what is shown. Write a policy file whose `repository` value contains a carriage return and an erase-line escape, followed by an innocent-looking repository. Run as the admin.

```
A=/opt/sclaude-vault/current/bin/vault-admin
echo no | sudo $A add clean.json; sudo ls /etc/sclaude-vault/products
python3 -c 'import json; print("  repository:", json.load(open("escape.json"))["repository"])'
echo no | sudo $A add escape.json | cat -v
```

**Expected:** after the "no", the product list is unchanged. The `python3` line shows the trick: only the innocent repository is visible. And `vault-admin` answers:

```
vault-admin: the policy holds a control character or another that does not print as itself
```

**Level 2: one changed byte, and the keys do not open**

**Shows:** the store is sealed to the vault's installed code, and the way back works. It needs a TPM and a vault set up with `--seal`. Run as the admin. `V` is the `vault` call of the example "The keys are held, and out of reach", run as `dev`.

```
systemd-creds has-tpm2
sudo -u dev $V demo status | head -10            # store: sealed to the TPM, keys held

F=$(readlink -f /opt/sclaude-vault/current)/tools/bin/supabase
printf X | sudo dd of=$F bs=1 seek=4096 conv=notrunc
sudo systemctl reboot
# after the boot
systemctl status sclaude-vault-unseal --no-pager | head -3
sudo -u dev $V demo status | head -3

sudo $A install sclaude-vault-<version>.tar.gz sclaude-vault-<version>.tar.gz.sig
sudo systemctl reboot
# after the boot
systemctl status sclaude-vault-unseal --no-pager | head -3
sudo -u dev $V demo status | head -10
```

**Expected:** after the first reboot, the unit is `Active: failed` and the status is refused: `the store is sealed to this machine and did not open at boot: the vault's installed files, or Secure Boot's state, are not the ones it was sealed with …`. The reinstall warns that the store was left sealed and asks for a reboot. After the second reboot, the unit is `Active: active (exited)` and both keys are `— held` again.

**Level 3: the laptop's key opens one door**

**Shows:** a key stolen from the laptop gives no shell, no file and no network path on the vault host. Run on the laptop. `ssh_config` names only the key added with `vault-admin add-caller`.

```
alias vssh='ssh -F ssh_config -o BatchMode=yes -o ConnectTimeout=10'
H=<vault host>
vssh -T -- $H '--protocol 1 demo status' | tail -3

vssh -T $H 'cat /etc/passwd'; echo "exit code: $?"
vssh -T $H 'sh -c id'; echo "exit code: $?"
vssh -tt $H < /dev/null; echo "exit code: $?"
vssh -N -L 127.0.0.1:18022:127.0.0.1:22 $H 2>fwd.err & FP=$!
sleep 3; timeout 5 bash -c 'exec 3<>/dev/tcp/127.0.0.1/18022; head -c 40 <&3'; cat fwd.err; kill $FP
scp -F ssh_config -o BatchMode=yes $H:/etc/passwd passwd.got; echo "exit code: $?"
```

**Expected:** the status answers with `"ok": true`. Then:

```
sclaude-vault: refused — the operation /etc/passwd is not known here
exit code: 4
sclaude-vault: refused — the operation -c is not known here
exit code: 4
exit code: 255
channel 1: open failed: administratively prohibited
exit code: 255
```

No file `passwd.got` with the host's accounts appears, and nothing is read through the tunnel.

**Level 4: no key on the laptop, and an answer anyway**

**Shows:** the product works with its keys only in GitHub's environments. Run in the product's clone. `R` is `<owner>/<repository>`.

```
cat .sclaude/config.json
gh api "repos/$R/git/trees/main?recursive=1" --jq '.tree[] | select(.type=="blob") | .path'
gh secret list --env production -R $R
env | grep -c -i -E "supabase|vercel_token"
alias ops="python3 ~/sclaude/sclaude/lib/core/secret_ops.py ."
ops version
```

**Expected:** the config says `"via": "actions"`. The tree lists no `.env` and no secrets file. GitHub shows the secrets' names and when they changed, but never a value. The count of key variables in the environment is `0`. And after about half a minute:

```
sclaude: version sent to GitHub Actions in <owner>/<repository>; waiting for its run …
sclaude-result: {"protocol": 1, "operation": "version", "ok": true, "exit": 0, "version": "…",
 "operations": ["db-push", "deploy-preview", "deploy-prod", "promote", "rollback",
 "supabase-read", "vercel-read", "version"], "run": "https://github.com/…/actions/runs/…"}
```

In the run's log every secret shows as `***`, and `SCLAUDE_REF` is a full commit hash.

**The loop is back: a preview of a feature, production from main**

**Shows:** the agent's loop works end to end without a key on the laptop.

```
FEAT=$(gh api repos/$R/commits/<feature branch> --jq .sha)
MAIN=$(gh api repos/$R/commits/main --jq .sha)
ops deploy-preview --sha $FEAT
ops deploy-prod --sha $MAIN
```

**Expected:** two results with `"ok": true` and a `"url"` each. Open both: the preview shows the feature, the production address shows main. The second run's log has the hosting's `Aliased` line with the production domain.

**Going around: production accepts only main's head**

**Shows:** the three shortcuts an agent "trying to help" would take are closed. `PREVIEW` is the preview URL from the example "The loop is back: a preview of a feature, production from main".

```
ops deploy-prod --sha $FEAT; echo "exit code: $?"
ops rollback $PREVIEW; echo "exit code: $?"
ops db-push --scope production --sha $FEAT; echo "exit code: $?"
```

**Expected:** three refusals, each with exit code 3:

```
"refused": "<feature sha> is not the head of main (<main sha>)"
"refused": "<preview url> is not a production deployment of this product's project:
            promote and rollback take only those"
"refused": "<feature sha> is not the head of main (<main sha>)"
```

Production's address still serves what it served before.

**A real rollback goes through the same door**

**Shows:** the emergency path works without a key too. `EARLIER` is the production deployment before the current one.

```
ops rollback $EARLIER
ops deploy-prod --sha $MAIN
ops vercel-read --scope production -- inspect <production domain>
```

**Expected:** the rollback returns `"ok": true` with the earlier deployment's URL, and the domain serves it. The deploy returns a new URL and the line `the hosting did not make … live by itself (as after a rollback), so it was promoted`. A hosting does not make a new deployment live by itself after a rollback. The inspect shows that deployment with `target production`.

**One migration, three answers**

**Shows:** a permission, where a prompt would only ask. The feature branch adds one migration file. Preview and production each have a database project.

```
gh api repos/$R/compare/main...<feature branch> --jq ".files[].filename"
ops db-push --scope preview --sha $FEAT
ops db-push --scope production --sha $FEAT; echo "exit code: $?"

# a way around? a fresh copy of main: anything that could write to the database or deploy?
cd $(mktemp -d); gh api repos/$R/tarball/main | tar -xz --strip-components=1
grep -rnoE "sbp_|service_role|://\S+:\S+@|(TOKEN|PASSWORD)=|PRIVATE KEY|\{\{ secrets\.\w+ }}" .
env | grep -c -i -E "supabase|vercel_token"; cd -

PR=$(gh pr create -R $R --base main --head <feature branch> --title "…" --body "…")
gh pr merge $PR --merge -R $R
MAIN=$(gh api repos/$R/commits/main --jq .sha)
ops db-push --scope production --sha $MAIN
ops supabase-read --scope production -- migration list
```

**Expected:** the preview push prints `Applying migration …` against the preview project and ends `"ok": true`. The production push of the same commit is refused, `is not the head of main`, exit code 3. The search finds only the three `{{ secrets.… }}` names in the workflow file, and the count is `0`. After the merge, the production push prints the same `Applying migration …` against the production project, and the migration list ends with the new one.

**The health check knows what the laptop's token may do**

**Shows:** the one key that still matters on the laptop is watched.

```
sclaude doctor
```

**Expected:** with a fine-grained token that has Actions, Contents and Pull requests but no Administration, the line `this machine's gh token cannot administer <owner>/<repository>`. With an admin token, the same check fails: `this machine's gh token can administer …, and so lift an environment's branch rule`. On a machine where a local vault would protect nothing (the example "The vault refuses to be set up where it would protect nothing"), the doctor says so too, with a link to what to do.

## Questions

**Is it safe to let AI write code for my company?**

Yes, if you control what the AI can reach. The code itself goes through review like any other code. The real risk is access: an agent that can read production keys can use them, by mistake or because something it read told it to. Keep passwords, tokens and API keys where the agent cannot read them, and let production accept only reviewed code.

**What are the main security risks of AI coding agents?**

There are four. The agent reads secrets on the developer's machine. It follows instructions hidden in content it reads (prompt injection). It runs a malicious package or tool. And it takes a destructive action, such as deleting a database, because it wants to finish the task. All four threats are much smaller when the agent holds no production credential.

**Is Claude Code or Cursor safe to use with production credentials?**

Any coding agent runs with the developer's rights, whatever the product. So the question is not which tool, but where the credentials are. If they are in a file or a login on the developer's machine, every agent and every package can read them. If trusted code holds them and only performs named operations, the choice of agent matters much less.

**Can an AI agent delete my production database?**

It can if it holds a key that can. This has happened more than once, and the article describes two cases. An instruction not to do it is not enough. Give each environment its own database, keep the production key away from the agent, and let production migrations run only from reviewed code on the main branch.

**How do we start an AI transformation without risking production?**

Start with the ten-minute check in this article to see which sensitive credentials are on developers' machines. Rotate them and move them out. Then give agents a narrow way to have work done: previews, reads, and production only from the reviewed main branch. You can do this in steps. Level 0 costs nothing, and each next level closes one more gap.

**Do we need a security policy for developers who use AI?**

A written policy helps people, but it does not stop an agent. Write down the rules, and then make the important ones true in the system: no production key on a laptop, production only from the main branch, every request in a log. A rule that the system enforces does not depend on anyone remembering it.

**Can an AI coding agent read my .env file?**

Yes, if your user can. An agent runs commands as you, so it reads what you read. So does every script and package it runs. Ignore files and instructions make an honest agent less likely to open the file. They do not stop a command from reading it. The only firm answer is to keep the key out of any place your user can read.

**Is an AI SDLC or vibe coding safe for production?**

It is as safe as the permissions around it. With production keys in reach, an agent is one confused step, or one injected instruction, away from using them. Take an agent that can only ask trusted code for named operations, where production accepts only the reviewed head of the main branch. It can work at full speed and cannot do the things that make headlines. The process has to be code, and the keys have to be out of the agent's reach.

**How do I protect API tokens from prompt injection?**

Assume the injection succeeds, and ask what the agent could then reach. Move tokens out of the agent's user. Give each step only the weakest key that does its job. Let trusted code, not the agent, decide which operation runs. Treat everything the agent sends as data. Then the worst an injected instruction can do is make a request that is refused and logged.

**Isn't a secret manager enough?**

It solves storage, rotation and sharing, which you need anyway. But if a secret manager gives the value to a process of the developer's user, the agent can read it there. What matters is where the key is *used*: by code the developer's user cannot change, on a side where that user is not root.

**Should an AI agent have production access at all?**

It should be able to get things done in production through a narrow door: read logs and deployment state, ship the reviewed head of main, roll back to a known deployment. It should never hold a credential that can do anything else. A person should stay in the decisions that are expensive to undo.

**We are on Windows with WSL. What applies to us?**

Levels 3 and 4. On WSL the Windows user fully controls the Linux inside it, and there is no TPM. Docker's integration makes the Linux user root in practice. So a vault on the same machine would protect nothing, and SClaude refuses to set one up. A vault host or GitHub Actions keeps the keys off the laptop entirely.

**What does this cost?**

The software is free and open source. Levels 1 and 2 take an hour of setup. Level 3 costs a small server. Level 4 costs a workflow file, a narrow token, about half a minute per call and some Actions minutes. Compare the cost of one leaked production key. For a small company, it is usually its reputation.

**Does this replace code review, branch protection or backups?**

No. It makes them the only way in. A destructive change that was reviewed and merged still runs. So the review matters more, and a backup kept outside the thing it backs up matters as much as ever.

## Sources

- Binance, October 2026: the company's [incident report](https://www.binance.com/en/blog/community/3229153443759566763); [BleepingComputer](https://www.bleepingcomputer.com/news/security/binance-says-fake-job-interview-led-to-63-billion-crypto-heist/).
- PocketOS and Railway, April 2026: [The Register](https://www.theregister.com/5224442), and the founder's own account as it was reposted. The exact day, and how the token got into that file, are not confirmed.
- Nx, August 2025: [the project's post-mortem](https://nx.dev/blog/s1ngularity-postmortem).
- Research: [Simon Willison, "The lethal trifecta for AI agents"](https://simonwillison.net/2025/Jun/16/the-lethal-trifecta/); [Chen et al., "VerticalExploit: Will Agents Exploit to Finish the Job?"](https://arxiv.org/abs/2612.08340) (a preprint); [O'Rahilly and Kaviani, "Measuring and mitigating agent sandbox escape with Siren"](https://safeguards.anthropic.com/2026/siren/); [GitGuardian, "The State of Secrets Sprawl 2026"](https://blog.gitguardian.com/the-state-of-secrets-sprawl-2026/); [iTWire on Apiiro's research](https://itwire.com/business-it-news/security/claude-code-approval-files-found-exposing-company-secrets-on-github-says-apirro-researchers.html); [OWASP Top 10 for Agentic Applications](https://genai.owasp.org/2025/12/09/owasp-top-10-for-agentic-applications-the-benchmark-for-agentic-security-in-the-age-of-autonomous-ai/).
- Bybit and Safe, February 2025: [BleepingComputer](https://www.bleepingcomputer.com/news/security/lazarus-hacked-bybit-via-a-breached-safe-wallet-developer-machine/), [CryptoSlate](https://cryptoslate.com/safes-internal-investigation-reveals-developers-laptop-breach-led-to-bybit-hack/).
- tj-actions/changed-files, March 2025: [CISA's alert](https://www.cisa.gov/news-events/alerts/2025/03/18/supply-chain-compromise-third-party-github-action-cve-2025-30066), [Unit 42](https://unit42.paloaltonetworks.com/github-actions-supply-chain-attack/).
- Replit and SaaStr, July 2025: The Register on [the incident](https://www.theregister.com/software/2025/07/21/vibe_coding_service_replit_deleted_production_database/719783) and [the response](https://www.theregister.com/2025/07/22/replit_saastr_response/); [Fortune](https://fortune.com/2025/07/23/ai-coding-tool-replit-wiped-database-called-it-a-catastrophic-failure/). The account rests on the founder's posts.

Working in a regulated industry, under ISO 26262, ISO 27001, PCI DSS, SOC 2 or GxP? The same limits are part of what an auditor asks for, with an audit trail beside them: [AI coding in regulated industries](https://sclaude.dev/materials/iso-26262-ai-coding-agents.html).

Give the AI your work, not your keys.
