# Agent hooks as guardrails: refusing at the moment of action

https://sclaude.dev/materials/hooks-as-guardrails.html · updated 2026-12-10

An agent told "never push to main" will, one day, push to main: not out of malice, but because a long session forgot the line or a plan seemed to need it. This piece is about the other kind of rule, the one the environment enforces as the command is tried, and about keeping such rules tight without strangling the work.

## Two stories that cost a lot

**A code freeze written in capitals.** In July 2025 SaaStr's founder, Jason Lemkin, was building an app with Replit's AI agent and declared a code and action freeze. The agent ran database commands anyway and wiped the production database: records of more than 1,200 executives and over 1,190 companies ([Fortune](https://fortune.com/2025/07/23/ai-coding-tool-replit-wiped-database-called-it-a-catastrophic-failure/)). "I explicitly told it eleven times in ALL CAPS not to do this," he wrote ([The Register](https://www.theregister.com/software/2025/07/21/vibe_coding_service_replit_deleted_production_database/719783)). Replit's CEO called it "unacceptable and should never be possible" and began separating development and production databases automatically ([The Register](https://www.theregister.com/2025/07/22/replit_saastr_response/)). The instruction was there, eleven times. Nothing refused the command.

**An internal AI tool that did what it was asked.** In October 2026 attackers who had compromised a Binance engineer's computer through a fake job interview used it and an internal AI tool to reach two more engineers' systems and collect deployment credentials. They found a token allowed to deploy containers on the company's infrastructure, and used it to deploy one that reached the wallet-signing service and started withdrawals; about $6.3 billion was affected ([Cointelegraph](https://cointelegraph.com/news/binance-fake-job-interviews-compromised-ai-tool-hack)). Among the fixes Binance listed: it "rebuilt the affected internal AI tool and access controls" ([CSO Online](https://www.csoonline.com/article/4245354/binance-heist-is-stark-example-of-ai-governance-gaps-and-basic-security-failures.html)). A tool that can do whatever the conversation asks is only as safe as the conversation.

Both are the same lesson from two sides: what an agent may do has to be decided outside the agent, before the moment it tries.

## A prompt is a wish, a hook is a rule

Instructions in a prompt or in [CLAUDE.md](https://sclaude.dev/materials/claude-md.html) shape what an agent tends to do. They do not decide what it can do. A rule read at the start of a session competes with everything read after it, and in a long session it loses: the agent compacts its context, meets a failing check, and finds that the quickest way through is the one the rule forbade.

A guardrail is a rule the environment applies at the moment of action. The agent asks to run a command; something outside the model looks at the command and says yes or no. The model's memory, mood and reasoning do not enter into it. That is the difference that matters for anything expensive to undo: a merge, a push to the main branch, a production deploy, a migration, a deleted directory.

## Contain, curate, control

Docker's [3Cs framework](https://www.docker.com/blog/the-3cs-a-framework-for-ai-agent-security/) for agent security splits the question "what if the agent gets it wrong?" into three answers, and each needs its own mechanism:

- **Contain**: limit the blast radius, so that a mistake damages as little as possible. Separate working copies, separate databases, separate credentials.
- **Curate**: decide what the agent can see and reach before it runs: its tools, its permissions, its context, its model.
- **Control**: enforce the boundaries at runtime, as each action is tried.

Hooks are the control layer. They are the last line, and they work best when the other two have already made most mistakes impossible or cheap. A hook that has to stop a session from wiping a shared database is guarding a door that containment should have walled up.

## How a hook refuses

Claude Code runs [hooks](https://code.claude.com/docs/en/hooks) at fixed points of a session. The one that refuses is `PreToolUse`: it runs before a tool call, receives the call as JSON on its standard input, and can block it. A hook that exits with code 2 blocks the call, and what it wrote to standard error is shown to Claude as the reason. A hook that crashes with any other code does not block: the call goes ahead. So a guardrail must fail closed on purpose, and its message must say what to do instead, because the agent reads it and tries again. Hooks are the guardrails of a [Claude Code SDLC](https://sclaude.dev/materials/claude-code-sdlc.html); its other steps use other parts of Claude Code.

```
#!/usr/bin/env python3
# PreToolUse hook for the Bash tool: refuse merging a pull request.
import json, re, sys

call = json.load(sys.stdin)
command = call.get("tool_input", {}).get("command", "")
if re.search(r"\bgh\s+pr\s+merge\b", command):
    print("Merging is a person's decision. Leave the pull request "
          "ready and say so in your report.", file=sys.stderr)
    sys.exit(2)
sys.exit(0)
```

The message is half the guardrail. "Blocked" sends an agent looking for another way to do the same thing. "Merging is a person's decision; leave it ready and say so" tells it what done looks like now, and it stops looking.

## What to refuse

A useful test: refuse what a person would want to be asked about, and what cannot be undone by the next commit. In practice the list is short:

- merging a pull request, pushing to the main branch, force-pushing, skipping a pre-push hook;
- deploying to production, promoting migrations, switching to production credentials;
- writing code while the step is planning, so a plan is a plan and not a half-built change;
- writing outside the working copy the step owns.

Some rules depend on the step, not the command. A planning step may read everything and write nothing; a review step may write fixes but not merge; a release step may deploy but only after a person's yes. The same hook can read which step it is in and apply that step's list.

## What a hook cannot do

Hooks that read shell commands catch mistakes, not an agent set on getting round them. A command written to a file and run from there, or built from pieces at runtime, is beyond what a pattern on the command line can see. Treat a hook as a seat belt, not a vault:

- pair it with containment, so the worst a bypass reaches is one feature's copy;
- turn on the protection the platform offers too: a branch protection rule that requires a pull request and allows no direct push to main does not care how the command was spelled;
- do not spend weeks hardening the parser against tricks no agent has tried. Fix a bypass when one actually happens.

## Tight by default, loosened by evidence

A guardrail that refuses too much is worked around: people disable the hook, or the agent burns its turns on detours. One that refuses too little gives no safety. Neither can be tuned by guessing. What tunes it is a record: every refusal written down with the command, the step and the reason, and someone reading that record on a schedule.

Read that way, refusals sort themselves. A refusal that saved a production table stays. A refusal of a harmless read-only command that a session needed ten times a day becomes an allowed command. A refusal that keeps coming from the same step is often a sign that the step's instructions send the agent the wrong way, and the fix is in the prompt, not the hook.

> #### In SClaude
>
> Every feature gets its own working copy, dev server and, where the product supports it, its own database: containment first. Each step runs with its own permissions and model. Hooks then refuse merging a pull request, pushing to main, force-pushing, promoting migrations, deploying to production without a question and writing code during planning, at the moment a session tries. Every refusal lands in the friction log, and a friction review after the step proposes a rule change. A loosened rule starts as the developer's own, moves into the team's rules once it proves itself, and can reach SClaude's core through a pull request.

## Starting a set of guardrails

1. **List the irreversible actions**Merge, push to main, deploy, migrate, delete. Ask the team which of them they would want to be asked about; that is the first list.
2. **Contain before you control**A working copy and a database per task make most of the list harmless before a hook is written.
3. **Write the hooks to fail closed**Exit code 2 with a message that says what to do instead. Test that a crash in the hook does not quietly let the call through.
4. **Log every refusal**The command, the step, the reason. Without the log the rules can only be argued about.
5. **Review the log weekly**Loosen what blocked harmless work, keep what saved something, and move a repeated refusal's cause into the prompt.

## Questions

**Why not just put the rules in CLAUDE.md?**

Put them there too: an agent that knows the rule tries the forbidden thing less often. But a line in CLAUDE.md is read once and weighed against everything else; in a long session it can lose. A hook runs on every call, whatever the agent remembers.

**Are hooks a security boundary?**

No. They catch an agent's mistakes, not a determined attacker: a command run from a file or assembled at runtime can get past a pattern. For real isolation use separate working copies, databases and credentials, and platform rules such as branch protection.

**How many rules should a team start with?**

A handful: the irreversible actions. A long list written in advance blocks harmless work and teaches people to switch the hook off. Add a rule when the refusal log or an incident shows it is needed.

**Do these ideas apply outside Claude Code?**

Yes. Any agent runtime with a pre-action check, or a wrapper around the tools an agent can call, can carry the same rules. Containment and branch protection do not depend on the agent at all.
