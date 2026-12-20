# instruments

Machine-level Claude Code helper scripts and skills. Not tied to any project —
they live here, symlinked into `~/.local/bin` and `~/.claude/skills`.

## English only

**Everything written in this repository is in English.** Comments, docstrings,
commit-adjacent prose, prompts, terminal output, log lines, error messages,
identifiers, test descriptions — all of it.

This is not a style preference. These tools print to a terminal and to a
Telegram bot that other people read, and the bot picks its language from
Telegram's `language_code`. A Russian string in shared code reaches a reader who
did not ask for it, and there is no mechanism to translate it on the way.

The rule covers new code and any line you touch in old code. Do not leave a
Russian comment standing next to an English one you just wrote.

### The three exceptions

These are load-bearing. Do not "fix" them.

1. **`keepawake/i18n.py`** — key → (Russian, English) pairs. The bot is
   deliberately bilingual and chooses by the client's language. Both halves
   stay; comments *around* them are English.

2. **`keepawake/docs.py`** — the same, for the bot's long-form docs sections.

3. **Cyrillic characters that match keystrokes**, in `sclaude/lib/core/picker.sh`
   (the `q` key). On a Russian keyboard layout `q` types as `й`. Removing it
   means a quit typed with that layout stops counting.

   Yes/no answers are deliberately *not* in this list: `is_yes`/`is_no` in
   `sclaude/lib/core/ui.sh` take only `y`, `yes`, `n`, `no` in any case, and `ask`
   re-asks until it gets one. Do not add Cyrillic or a default back.

### Nothing in Russian where a reader looks

<!-- Added by Claude on 2026-12-14 at the user's request. -->

**Whatever a user or a reader sees on GitHub or on the site has no Cyrillic, no
mention of Russian, and no `ru` locale or address.** That is the site and its
materials, the decks, the README, the guides in `docs/`, the wiki, screenshots,
animations, videos and share cards, alt texts and captions, and what is written
on GitHub: commit messages, release notes, issues, pull requests.

- An example in another language is needed: take Portuguese, Spanish or German.
- A screenshot or a frame of a video is looked at in full before it goes in,
  its language menu and small print too. One that shows Cyrillic, Ukrainian and
  other languages written in it included, is replaced by another moment, not
  blurred.
- The bot's second language is described as "the language of your Telegram app",
  not by name.

The code behind it is not content: the three exceptions above, the code that
serves them and their tests stay, and so does this file. `tests/site.py`
reads the texts (`NO_RUSSIAN`); a picture only a person or a session can read.

### Strings that are coupled across files

Some text is compared, grepped for or quoted elsewhere. Changing one side alone
breaks the other silently — grep before you edit:

- A feature built in parts (`sclaude/lib/tree/parts.sh`): the plan's
  `## Parts` section, its `### Part <n> — <title>` headings and a criterion's
  `[part <n>]` are spelled out for step 1 in `sclaude/prompts/plan.md` ("If I
  choose to split") and read by `plan_parts.py` (`SECTION`, `PART`, `TAG`),
  which `acceptance.py --part` filters each part's criteria by;
  `tests/plan-split.py` checks the shape the prompt shows is the one read.
  The `<if:in-parts>`/`<if:parts-built>`/`<if:parts-done>`/`<if:asks-accept>`/
  `<if:part-alone>` keys and `<part>`, `<parts>`, `<part-base>`,
  `<umbrella>`, `<base>` are set by `render_prompt` in `prompt.sh` for
  `code.md` and `pr.md`, by the phase `parts_building`/`parts_whole` in
  `parts.sh` and by `partAccept` (`project_part_accept` in `project.sh`,
  `CHOICES` in `config_menu.py`); `tests/parts.py` renders them. `parts
  built`, `parts accepted`, `parts joined` and `parts stop` rows are read by
  `_part_of` in `process_history.py`; `tests/process.py` plays them. The
  accepted parts become one branch (`parts_join`); a feature's branch that
  does not merge into the last part goes to the sync session
  (`parts_merge_in` → `sync_with_main`) with `SYNC_FROM`/`SYNC_REF` set to
  it: the sync session's path in `sync.sh` reads it through `sync_source`
  (`merge_build_check`, about main alone, is not reached from there), and
  `sync.md` takes `<from>` and `<if:from-parts>` from it; `tests/parts.py`
  runs the hand-over. `parts.<n>.range`, written by the join, is what
  `draft`/`files` in `review_blocks.py` read; `tests/review-blocks.py`
  writes the shape parts.sh writes.

  <!-- Changed by Claude on 2026-11-08 at the user's decision: a split
  feature stays one issue, one plan and one QA, built in parts inside step 2,
  a pull request for each into the feature's branch; before, the later parts
  became issues of their own. -->

  <!-- Changed by Claude on 2026-11-08 at the user's decision: the parts are
  built first and the whole accepted once; only then is each part's pull
  request opened and reviewed, one by one, in the order they were built — a
  review spent before the person has seen the feature is thrown away by their
  first large remark. -->

  <!-- Changed by Claude on 2026-11-12 at the user's decision: the parts
  are for building and showing; accepted, they become one branch and one
  pull request, which the review reads in blocks of its own (below). A
  pull request per part saw its neighbours stale and its later parts lag
  behind its review. -->

- The plan's `## After the deploy` section — what the person runs by hand
  once production is live — is spelled out in `sclaude/prompts/plan.md`,
  `code.md` and `review.md` and read by `SECTION` in
  `sclaude/lib/ship/after_deploy.py`, which `after_deploy_tell` in
  `deploy.sh` says as the production pass ends; `tests/after-deploy.py`
  checks the prompts name what the parser reads. Renamed on one side alone,
  the steps are written down and never said. The plan's `## Stays as it is`
  — what the feature must leave untouched — is named the same way in
  `plan.md`, `code.md` and `review.md` and in `local_review_prompt`
  (`local_review.sh`); the same test checks them.

  <!-- Added by Claude on 2026-12-04 at the user's request, in a
  retrospective: a step left for the person after the deploy was said only
  in a session's report, and forgotten by the time production went out. -->

- A pull request read in review blocks (`sclaude/lib/review/review_blocks.sh`,
  `review_blocks.py`): the cut, `.sclaude/local/feature/review-blocks.json`,
  is named by `blocks_file`, `FEATURE_BLOCKS` and `BLOCKS_FILE` in
  `pr_context.py`, and its presence makes `project_review_mode` in
  `project.sh` and `review_mode` in `pr_context.py` answer `local` over a
  github answer; whether the project's CI still counts then is
  `project_review_in_blocks` in `project.sh` (with `<if:actions-off>` in
  `prompt.sh`) and `in_blocks` in `pr_context.py`, the same condition; the
  journal's `block`/`read` come from `SCLAUDE_REVIEW_BLOCK`/
  `SCLAUDE_REVIEW_READ`, set by `local_review_run` and read by `tag`,
  `first`, `round`, `cached` and `whole` in `local_review.py` — `whole`
  names the head of a block's last `read: first` run, from which
  `blocks_stale` (`stale` in `review_blocks.py`) counts the change that
  has a block read whole again; a block's `id` (its name for good,
  `ident`, `blocks_id`) is what `SCLAUDE_REVIEW_BLOCK`, the journal's
  `block` and the history's `blocks closed`/`blocks split` carry, and a
  split's parts are named after it (`split` in `review_blocks.py`, the
  part ids `process_review.js` reads back for its mark); the split's
  answer shape is spelled out by `blocks_split_prompt` and checked by
  `split`; the size a block is cut and split against when the project sets
  none is `SIZE` in `review_blocks.py`, which the map reports, and the
  fallback of `reviewBlocks.size` in `blocks_size` (`review_blocks.sh`); `earlier`, the cut before a split, is read by `review_map.py`
  for the page; `<if:in-blocks>`,
  `<block>`, `<blocks>`, `<block-title>` are set by `render_prompt` for
  `review.md`; the cut's JSON shape is spelled out to its session by
  `blocks_cut_prompt` and checked by `validate`. `tests/review-blocks.py`
  runs each side, `tests/parts.py` renders the review prompt.

  <!-- Added by Claude on 2026-11-12 at the user's request, with review
  blocks. -->

- The site's top navigation is written three times: by hand in
  `docs/index.html` and `docs/contact.html`, and as `NAV` in `site/build.py`
  for the roadmap, the materials hub, every material and the team page (built
  from `site/roadmap.html`, `site/materials/` and `site/team.json` with
  `site/team_page.py`; edit those, never the built pages; the build stamps the glossary's version into the two hand-written
  pages' `glossary.js?v=` tag, which `--check` then reads as theirs). `tests/site.py` fails on a built page that is stale, on a broken
  link or anchor between them, and on a hand-written nav without the two
  page buttons or the glossary's i button (`data-glossary`), which
  `docs/glossary.js` — built from `site/glossary.html` and
  `site/glossary.js` — opens on every page that loads it.

- The site's config emulator, `docs/process-emulator.js`, picks a map from
  `docs/presentations/process_configs.json` by the settings' values: they are
  `FIELDS` there and `settings()` in `docs/presentations/process_configs.py`,
  what one setting forces on another is `held()` and `settings()` too, and a
  block's note and name are read off the drawing by `data-d`, `data-key`, `.t`
  and `.shape`. `_autoRun`, which that module sets, is read by `setting` in
  `process_config.py` (`auto.run`). `tests/process.py` checks the values and
  that the file is current; a value forced on one side alone leaves the last
  map under the new settings.

  <!-- Added by Claude on 2026-12-14 in a review of the emulator. -->

- Three addresses on sclaude.dev belong to the tool, and installed copies
  keep printing or naming them, so none moves (`site/README.md`, "What
  sclaude itself reads from the site"). `https://sclaude.dev/help/#<code>`,
  the `what to do:` line under a message (in the shell modules, `install.sh`,
  `keepawake/telegramd.py`), opens the entry of `docs/troubleshooting.md`
  that starts with `<a id="<code>"></a>`; `help_page` in
  `site/build.py` builds it into `docs/help/index.html`.
  `tests/help-links.py` fails on a code with no entry, an entry no line
  names, and a page without the id. `https://sclaude.dev/schema/config.json`
  is `ADDRESS` in `sclaude/lib/core/config_schema.py`, written into
  `docs/schema/config.json` by the build from the example's README sections
  (`explanations`) and `CHOICES`, named in `config.example.json` and in the
  proposal `project_init.py` writes, and passed over, like the example's
  `README`, by `NOT_SECTIONS` in `config_menu.py`, which `rows` there and
  the bot's menu in `keepawake/project_config.py` both read; a README section added without a shape in `SHAPES`
  stops the build, and `tests/config-schema.py` checks the example, the
  choices and the shell's reads against it. `https://sclaude.dev/install` is
  `docs/install`, shown in the README, `docs/setup.md`, `docs/index.html`, the
  wiki's Home and Getting-Started and both halves of `keepawake/docs.py`;
  `tests/get-sclaude.py` runs it.

  Its clone leaves the site out (`--filter=blob:none` and a sparse-checkout,
  which the workshops' worktrees inherit): `site/` and `docs/` but its
  guides (`docs/*.md`, `docs/presentations/README.md`), `docs/schema/` and
  `docs/install`. So nothing sclaude runs, or a test outside the site's
  needs, may live there; a test that reads the site checks it only where
  `SITE_HERE` in `tests/lib/benchlib.py` says it is here, or a
  contributor's workshop goes red on a file their copy never had. A maintainer's workshop, which
  goes to main, takes the whole tree in its worktree (`workshop_whole` in
  `workshop.sh`, called by `workshop_make` and the workbench);
  `product_paths` in `workshop.py` reads sclaude's files from git, not the
  disk. `tests/get-sclaude.py` applies the patterns with a real git,
  `tests/workshop.py` runs `workshop_whole`.

  <!-- Added by Claude on 2026-12-08 at the user's request: a future user
  should not download files sclaude does not need — each one reads as a
  risk — and the maintainer's whole checkout stays as it is. -->

  <!-- Added by Claude on 2026-12-05 at the user's request: the domain
  sclaude.dev gives sclaude's messages a help page, its config a schema and
  its install one line. -->

- Auto mode (`sclaude/lib/commands/auto_run.sh`): its record,
  `.git/sclaude/auto.json` (`auto_record`), is written and read through
  `sclaude/lib/github/auto_queue.py` (`rec`, `owns`, `next`), whose
  `prompt` spells out the answer shape `answer_of`/`order` read. The word
  the watcher writes for a plan auto mode takes as approved, `next-auto`
  (`session_watch_start`, from `session_end.py plan-open`), is taken by
  `session_ctl_take` in `pane.sh` and read by `session_ended` in `run.sh`
  (`SESSION_HOW="auto mode"`); `<if:auto-run>` in `plan.md` and `code.md`, and
  `<if:not-auto-run>` in `code.md`, are
  set by `render_prompt` in `prompt.sh`, which turns `<if:asks-accept>` off
  under it; the picker's `auto` choice (`pick_start`) is run by
  `start_feature`; the stop words `feature`, `step`, `rebuild` are
  written by `auto_stop_cmd` and [a] in `pane.sh` and read by `auto_loop`
  and `stop_asked`; the record's `ending`, set by `auto_forget` and cleared by a plain
  `auto_carry_on` and `auto_stop_cmd none`, is read by `auto_ending` for
  `auto_loop`, `auto_outcome`, `auto_end` and `auto_status`. `tests/auto-run.py` checks each side, `tests/blockers.py`
  the picker's rows.

  <!-- Added by Claude on 2026-12-07 at the user's request, with auto mode. -->

- A product's keys in a vault or its GitHub Actions (`vault/PLAN.md`): the
  operation names are `operations` in `vault/operations.json`, which
  `vault/vault.py` runs, `sclaude/templates/sclaude-ship.yml` takes as its
  `operation` input and `sclaude/lib/core/secret_ops.py` sends (`run`,
  `way_for` by each one's `scope` and `where`) — the ship code's
  `secret_op`/`secret_op_tree` lines (`vercel.sh`, `deploy.sh`,
  `rollback.sh`) and `through_vault` in `key_broker.py` name them too; the
  result line's prefix `sclaude-result: ` is `RESULT` in `vault.py`,
  `RESULT_PREFIX` in `secret_ops.py` and `ship_actions.py`, and what
  `secret_op_block` in `vercel.sh` reads the deployment's `url` from
  (`--url`); the protocol number is `PROTOCOL` on all three; the vault's path
  under sudo, `VAULT_BIN` in `secret_ops.py`, is word for word the command
  `sudoers_text` in `vault/vault_admin.py` writes (sudo matches a rule's
  command exactly); the workflow's inputs, `run-name` and artifact are
  `INPUTS`, `RUN_NAME` and `ARTIFACT` in
  `sclaude/lib/github/ship_actions.py`; and `secrets.via`/`secrets.vault`
  are spelled in `sclaude/config.example.json`'s README, `SHAPES` in
  `config_schema.py` (`VIA`), `docs/config.md` and `parse_way`/
  `product_id` in `secret_ops.py`, whose `has_via` is the one test every
  change for it sits behind (`secrets_via` in `project.sh` asks it). A key
  the broker takes through the vault's `hand-over` is named after its
  service (`through_vault`), as `docs/config.md` says. A tree operation
  through Actions first pushes the feature's commit to the hidden ref
  `refs/sclaude/preview/<branch>` (`PREVIEW_REF`, `secret_op_tree` in
  `project.sh`), which `preview_ref_drop` deletes when `remove_worktree` in
  `worktree.sh` removes the tree, and which `docs/setup.md`'s contract names;
  `tests/secret-ops.py` runs the push, a failed one and the drop. The help codes
  `vault-config`, `vault-missing`, `vault-unreachable`, `vault-old`, `vault-sealed` and
  `vault-unsafe` are entries of `docs/troubleshooting.md`.
  `tests/secret-ops.py` runs the seam against a fake sudo, ssh and gh and
  holds a product without `via` unchanged; `tests/vault.py`,
  `tests/vault-install.py`, `tests/ship-actions.py` and
  `tests/ship-contract.py` check the other sides. The workflow's contract is
  spelled out for products in `docs/setup.md` ("What sclaude reads from your
  ship workflow"), which `tests/ship-contract.py` reads for every coupled
  string. A vault release is what `.github/release.py` builds and signs
  (`vault_assets`: `VAULT_NAMESPACE`, `VAULT_VERSION`, the archive's layout,
  of `tools/` only `VAULT_TOOL_INPUTS`, the Vercel CLI's `package.json` and
  lockfile) and what `cmd_install` in `vault/vault_admin.py` verifies and
  unpacks (`NAMESPACE`, `SIGNER`, `VERSION_LINE`, `NEEDED`, `TOOL_INPUTS`,
  `check_tools`); `tests/release.py` installs an archive release.py signed
  with vault_admin's own code. The tools themselves are fetched on the
  machine by `vault-admin tools` (`install_tools`, into `tools/bin/`, which
  is `Paths.tools` in `vault.py`, `tool()` and the status's `tool_lines`)
  against `vault/tools.lock`: its `supabase-<os>-<arch>` lines carry the
  version `SUPABASE_CLI_VERSION` in `sclaude/templates/sclaude-ship.yml`
  pins (`tests/ship-contract.py`) and the sha256s of the Supabase CLI's
  published `checksums.txt`, its `vercel` line the sha256 of
  `vault/tools/vercel/package-lock.json` and `package.json`'s vercel version
  (`tests/vault.py`): a lockfile updated without its line refuses every
  install, and a version bumped in the workflow alone leaves the vault on the
  old CLI. The asset names
  (`sclaude-vault-<version>.tar.gz`, `.sig`, `VAULT_SIGNER_FILE`) are the
  patterns `vault_release_lines` in `sclaude/lib/commands/vault.sh` prints. The
  commit `release.py publish` prints and writes under "Checks" as
  `SCLAUDE_REF for a product's sclaude-ship.yml: <sha>` is what the
  template's `SCLAUDE_REF` takes, and its check step refuses anything but a
  full sha; the Vercel CLI it installs is the lockfile in
  `vault/tools/vercel/`, from sclaude's checkout at that sha. The template
  runs `python3 sclaude/vault/vault.py --actions` on a runner
  (`GITHUB_ACTIONS`, which `actions_main` asks for), never `vault/bin/vault`,
  which refuses `--actions`. The way out of a sealed store that did not
  open, `vault-admin seal --discard`, is named by `load_keys` in `vault.py`,
  `REOPEN` in `vault_admin.py` and the `vault-sealed` entry;
  `tests/vault-install.py` runs it.

  <!-- Added by Claude on 2026-12-10 at the user's request, with the vault. -->

- `KeepAwake.ps1` and `keepawake/hold_loop.py` (the holding side of
  `keepawake-linux` and `keepawake-macos`) write hold-log lines that
  `bin/keepawake` greps for (`hold set|hold released|holding`);
  `tests/keepawake-linux.py` checks all three sides. `hold_loop.py` alone
  writes `holding: <stuck_text>` for a release that left part of the hold
  in place, which the grep's `holding` takes too.
- The sudoers rule `install.sh` writes for the lid (`lid_rule_text`) names
  `/usr/bin/pmset -a disablesleep 1` and `… 0`, word for word what
  `bin/keepawake-macos` runs through `sudo -n` (`pmset_command`,
  `lid_allowed`); sudo matches a rule's command exactly, so a spelling
  changed on one side alone leaves the lid unheld without an error.
  `tests/keepawake-macos.py` checks the two agree.
- A macOS agent's label is its template's name, `launchd/<label>.plist`,
  which `install.sh` writes and loads and `launchd_labels` in
  `sclaude/lib/core/launchd.sh` lists (`sclaude.*` the core, `keepawake*` the
  extras). The same label is written out in `LABELS` and `LOG_FILES` in
  `keepawake/units.py` (each `LABELS` key a unit in `systemd/`), in
  `service_up`/`unit_state` in `bin/keepawake`, in `install.sh`'s port table
  and bot exception, in `doctor.sh` and in the `launchctl print` lines of
  `keepawake/docs.py`; the gate's socket name, `LAUNCHD_SOCKET` in
  `bin/sclaude-proxy`, is the key under `Sockets` in `sclaude.gate.plist`.
  `tests/launchd-labels.py` checks each. Renamed on one side alone, the
  bot's buttons and `keepawake status` ask after an agent that is not there
  and say "not installed", without an error.
- `sclaude/lib/core/procinfo.sh` and `procinfo.py` answer the same questions
  about other processes and ports, the shell's callers and Python's; on
  macOS the shell hands the environment to `procinfo.py env-has` and
  `env-anywhere` by name. `tests/procinfo.py` runs both halves on a real
  process and checks the subcommands the shell calls are ones `main` takes.

  <!-- Added by Claude on 2026-11-17 at the user's request, finishing the
  macOS port taken in from a contributor's branch. -->
- The site's endpoints for AI agents, `site/agents/worker.js`, read
  `docs/agents/index.json` as `agents_index` in `site/build.py` writes it
  (`materials` with `id`, `title`, `description`, `url`, `markdown`,
  `text`…; `help` with `code`, `title`, `description`, `url`,
  `text`), and map a page to its Markdown
  twin by the addresses the build gives them (`twin`); its Server Card, AI
  Catalog, agents.json and OpenAPI name `/mcp` and `/ask` and are checked
  against them. The Server Card (`serverCard`, `VERSION`) repeats the MCP Registry
  entry, `site/agents/server.json`. `tests/agents.py` runs the Worker on the built `docs/` and fails on an
  address no route of `site/agents/routes.py` takes and on a card that
  differs from the entry.
- A release and its page: `.github/release.py publish` hands `gh release
  create` the title (the first line of `notes`) and the notes, and the
  workflow (`.github/workflows/release.yml`) hands GitHub's releases JSON to
  `site/build.py --releases`, read by `read_releases` (`tag_name`, `name`,
  `body`, `published_at`, `html_url`, `draft`). `tests/release.py` checks the
  script, and that the workflow holds no token for tags, still builds with
  `--releases` and runs on `release: published`; `tests/site.py` a build
  with releases.
- The reference board, `sclaude/templates/board.json`, is the `board`
  section `sclaude/config.example.json` shows: its columns' `role`/`name`
  are what `board_setup.py` writes into a product's config after making or
  completing a board, and its roles are `BOARD_ROLES` in
  `project_init.py`. `tests/board-setup.py` checks the three agree.
- Whether a Telegram bot is set up, `notify_configured` in
  `sclaude/lib/core/io.sh`, reads the same file and keys as
  `bin/sclaude-notify` (`ENV_FILE`, `KEEPAWAKE_BOT_TOKEN`, `KEEPAWAKE_CHAT_ID`);
  the QA watch's lines (`watch_armed_said`, `qa_wait`) promise a Telegram
  message only when it says yes. `tests/qa-return.py` runs both answers.
- `keepawake status` prints the section headings `HOLD` and `HEALTH`; both
  halves of `docs.py` quote them, and `tests/keepawake.py` asserts on them.
- `OWN_MARKERS` in `sclaude/hooks/collect-denials.py` must match the text the
  hooks actually emit; `tests/hooks.py` guards this.
- The issue-comment markers (`REQUEST`, `AC_OPEN`/`AC_CLOSE`, `STATUS`) are
  declared once, in `sclaude/lib/github/issue_comments.py`, and imported elsewhere;
  `sclaude/prompts/plan.md` and `status.md` spell them out for the model.
  `tests/status.py` fails if a copy reappears in `github.sh` or the modules
  split from it (`issue_sync.sh`, `board.sh`, `outcome.sh`).
- `.sclaude/local/feature/review-yours` — the review threads the person decided to leave —
  is named by `YOURS_FILE` in `sclaude/lib/review/pr_context.py` and spelled out in
  `sclaude/prompts/review.md`, which tells the session its line format;
  `tests/parallel.py` checks the two agree.
- `NIGHT_MARK` in `sclaude/lib/review/pr_context.py` — what a night session's
  decision carries in `review-yours` — is spelled out in
  `sclaude/prompts/review.md`, which writes it at night and asks the person
  about such threads by day, and counted by `night_yours` for
  `review_night_offer` in `sclaude/lib/review/review_gate.sh`, which on the person's yes
  moves their lines to `NIGHT_FILE` (`review-night`, `night_take`) for the
  snapshot to mark them to be asked about; `tests/parallel.py` checks the
  sides agree. Reworded on one side alone, the morning offer never comes and
  the threads wait for the person's hand.

  <!-- Added by Claude on 2026-11-03 at the user's request: a night decision
  is confirmed by the person in the morning, and resolved by the session. -->
- `findings_explained` and `review_unfinished` in `pr_context.py` read the
  findings check that the project's `claude-code-review.yml` writes: its title
  ("N unresolved review findings", `UNTHREADED_TITLE`, `UNFINISHED_TITLE`), its
  `external_id` and the `#discussion_r…` links in its summary. Change that
  workflow's wording and this reads every red check as real again. The
  contract is written out for products in `docs/setup.md` ("What sclaude reads
  from your review workflow") and shown by `sclaude/templates/claude-code-review.yml`;
  `tests/review-contract.py` fails when a coupled string is missing from either.
  The workflow's `REVIEW_CAP` is `LOCAL_REVIEW_CAP` in `local_review.sh`, the
  cap of the skill's recipe for the model and level both run at; the same
  test fails when they differ.

  <!-- Changed by Claude on 2026-11-20 at the user's request: other products
  need to know what their review workflow has to write for sclaude. -->

- `closed/<id>.json` in a question channel (`.git/sclaude/` or a feature's
  `.git/sclaude/ask/<slug>/`) — how a question ended — is written by
  `ask_closed` in `sclaude/lib/core/io.sh` and read by `CLOSED_DIR`/`closed_asks` in
  `keepawake/asks.py`, which turns the question's message into the answer
  by it; without the record the message is deleted as unanswered.
  `tests/io.py` checks what is written, `tests/keepawake.py` what is read.
- The feature channel `.git/sclaude/ask/<slug>/` (`ask_channel` in `io.sh`,
  `ask_channels` in `asks.py`), the bot's record of a feature
  `telegram.json` and the clean-up's `ended` mark (`ask_record`,
  `ask_feature_end` in `io.sh`; `FEATURE_RECORD`, `ENDED_MARK` in
  `topics.py`) are named on both sides; `tests/io.py` and
  `tests/keepawake.py` check each side. `bin/sclaude-notify --in` reads the
  topic from that record's `thread` too; `tests/keepawake.py` checks it
  names the same file.
- `.sclaude/local/feature/closing` — a worktree whose removal has begun — is
  written by `stop_dev` in `sclaude/lib/tree/worktree.sh` (and taken back off when
  git refuses the removal), and honoured by `sclaude-proxy` (no lazy start)
  and by `CLOSING_MARK` in `keepawake/topics.py` (the menu offers the
  feature no more); `tests/ports.py`, `tests/proxy.py` and
  `tests/keepawake.py` check each side.
- `notes/` in a feature's channel — messages that ask nothing, such as where
  the review stands after each round — is written by `ask_notice` in
  `sclaude/lib/core/io.sh` and read by `NOTES_DIR` in `keepawake/notices.py`;
  `tests/notices.py` runs both sides. So does `notes/feed.tsv` — what sclaude
  prints about a feature, one tab-separated line each — written by `ask_feed`
  in `io.sh` and read by `FEED_FILE` in `notices.py`; `bin/sclaude-notify --in`
  writes a phase line there too while widgets are on (`into_feed`, imports
  `FEED_FILE` and `OWN_ICON`), and `tests/widgets.py` reads what it wrote.
  Its fifth column is the activity's tag — `o:`/`c:<key>` from `phase_tag`
  in `steps.sh`, which `phase_line` ends with, `t:<kind>` under
  `FEED_TAIL` — written by `ask_feed` and by `sclaude-notify`'s `into_feed`
  (which sends a tagged line there with widgets off too) and read by
  `tag_of` in `keepawake/activities.py`, which edits an activity's end into
  its start (`RECORD_FILE`,
  `notes/activities.json`); `tests/notices.py` runs both sides,
  `tests/widgets.py` the notify's. A tag spelled differently on one side
  leaves every start and end two messages again, without an error; a
  printer of a phase line past `ask_feed` takes the tag off (`phase_plain`).
  A running process's widget keeps its record beside it, `notes/process.json`
  (`PROC_FILE` in `keepawake/processes.py`). The text itself is the file that
  `SCLAUDE_REPORT_BRIEF` names to `sclaude/lib/review/review_report.py`
  (`review_report` in `review_gate.sh`).

- The journal of a feature's topic, `.sclaude/local/feature/telegram-log.jsonl`,
  is named by `FILE` in `keepawake/tg_journal.py`, which `Bot.call` in
  `keepawake/botapi.py`, the update loop in `keepawake/telegramd.py` and
  `journal` in `bin/sclaude-notify` write through, and by `run_retro` in
  `sclaude/lib/improve/retro.sh`, which hands it to `retro.md` and
  `retro-again.md` as `<telegram-log>`; an edit or a deletion finds its
  topic in the record of a topic's messages (below). `tests/tg-journal.py`,
  `tests/keepawake.py`, `tests/terminal.py` and `tests/render.py` check each
  side. Renamed on one side alone, the journal is written where the
  retrospective never looks.

  <!-- Added by Claude on 2026-11-22 at the user's request, in a
  retrospective: Telegram kept no history to tell a message sent twice from
  one sent once, and the retrospective is to read what went there. -->

- The regression queue's holder note, `.regression.lock.holder` in the dev
  registry, is written by `lock_take` (`sclaude/lib/core/lock.sh`, worded at
  its call in `sclaude/lib/ship/regression.sh`: "<slug>, the <stage>
  regression, since HH:MM (pid N)") and read by `regression_held` in
  `keepawake/sessions.py` (`HOLDER_NOTE`), which believes a running
  regression only while that pid, or the run's own `regression.<stage>.pid`
  that `regression_run_body` writes beside its status, lives and runs
  sclaude (`regression_alive`) — on the feature's
  card (`sclaude_busy`) and in the check that keeps Continue from starting a
  second sclaude (`feature_busy`); `tests/webmenu.py` writes the shape
  regression.sh writes. Reworded on one side alone, the card stops saying a
  regression is running, and Continue starts a second sclaude mid-run.
  `regression_running` in `tests/run` reads the note's `(pid N)` too, and
  then the lock itself, to run the benches on half the cores beside a
  regression; `tests/webmenu.py` checks its pattern takes the pid out of
  that shape.

  <!-- Added by Claude on 2026-11-24 at the user's request, in a
  retrospective: the card said no session was open while sclaude ran a
  regression, and then said one ran for hours after it was killed. -->

- The dev registry's default, `$HOME/.claude/sclaude/dev` (`DEV_REGISTRY` in
  `sclaude/lib/tree/worktree.sh`), is repeated by `bin/wsl-update`, which
  reads the products from it; `tests/wsl-update.py` checks the two agree.

- The record of a topic's messages, `~/.local/state/keepawake/topics/<thread>`
  (`KEEPAWAKE_TOPICS` in tests), is named once, by `topic_ledger` in
  `keepawake/state.py`. It is written by `remember_in_topic` in
  `keepawake/topics.py` and by `bin/sclaude-notify`, which sends past the
  bot and imports the function, and read by `clear_topic_messages`, which
  deletes them with the topic; `tests/keepawake.py` runs both writers.

- The cycle's steps are one table, `sclaude/lib/core/cycle_steps.py`: their
  order, each one's launch and the icons sclaude's lines open with (the bot's
  words for the cycle's places stay in `i18n.py`, as `cycle.<name>`). The
  shell reads
  `cycle_steps.sh`, written from it (`python3 cycle_steps.py sh >
  cycle_steps.sh`) and committed — `STEPS`, `AFTER_STEPS`, `STEP_SPEC` and
  `PHASE_ICON` for `phase_icon` and `cycle_number` in `steps.sh`; the bot reads
  the table itself (`keepawake/cycle_table.py`) for `PHASE_ICONS` in
  `notices.py` and the order of `act.steps` in `i18n.py`; the process map for
  the steps' `SPEC`; the issue's summary gets `cycle_total` as
  `SCLAUDE_TOTAL`. `tests/session_names.py` fails when `cycle_steps.sh` is not
  what the table writes, or a place has no `cycle.<name>` in `i18n.py`. A step added there goes into `cycle_steps.sh` in the same change.
  `pane_icon` still maps a session's name to its kind by pattern.
  `feed_groups` in `notices.py` also reads `phase_words`' verbs: a line saying
  `started` or `resumed` opens a step's message and the `✅` of a step's
  `done` closes it, so a step's lines are not mixed with the next one's;
  `tests/notices.py` runs it on those lines.

  <!-- Changed by Claude on 2026-11-05 with the steps' table: the icons and
  the names were copies kept in step by a test; now there is one list. -->

  <!-- Added by Claude on 2026-10-24 with step 5, the sync with main: the
  steps after it moved up by one, and a list one short marks the wrong one. -->

- The sign-in link `<dev-url>/__sclaude/login?as=<email>&next=<path>` and
  `/__sclaude/users` are spelled out for the session in
  `sclaude/prompts/_dev-server.md` and served by `login_page`/`users_page` in
  `bin/sclaude-proxy` (`dev_login.py` issues the token), and built by
  `skills/sdemo/demo.py` (with `f=` on the phone's origin, `phone_origin` in
  `keepawake/phone_access.py`); `tests/dev-login.py` runs the proxy and checks
  the prompt and demo.py's links name the same.

  <!-- Added by Claude on 2026-10-31 with signing in as another user. -->

- A recorded demo, `.sclaude/local/demo/<id>/` in a feature's tree, is made
  by `DEMO_DIR` in `skills/sdemo/demo.py` and served by `DEMO_DIR` and
  `DEMO_PREFIX` (`demo_file`) in `bin/sclaude-proxy`; the files in it are
  named by `skills/sdemo/play.mjs`, and the page is `player.html` with its
  `/*DEMO*/` and `/*FEATURE*/` markers filled by play.mjs. `latest_demo` in
  the proxy reads the newest one's `demo.json` for the list of features and
  for the process map's link (`demo` of `page` in `sclaude/lib/flow/process_page.py`). The script's
  helpers (`d.say`, `d.click`…) are spelled out for the session in
  `skills/sdemo/SKILL.md`. `tests/dev-login.py` checks the two sides of the
  directory and the address. Both pages carry `deeplink.js` inline, and the
  proxy puts the current file in its place as a page goes out (`demo_page`),
  finding it by the file's first line (`DEMO_SCRIPT_HEAD`): reword that line
  and old pages keep the player they were recorded with; the same test
  checks the swap. A file a scenario keeps for the person's own try
  (`byHand`, `d.download`/`d.save`) is named `FILE_PREFIX…` by play.mjs and
  served as a download of any kind by the proxy's `DEMO_FILE_PREFIX`; the
  ✋ block that offers it is `byHand` in `player.html` and `hand_block` in
  demo.py, and the panel beside the video in full screen is `data-hand`,
  written by `handData` in `player.html` and `hand_data` in demo.py from the
  recording's `hand` step (`d.handOver` in play.mjs) and read by deeplink.js. `tests/dev-login.py` checks the prefix, `tests/demo-refresh.py`
  the feature's page, `tests/demo-again.py` that a retry keeps the file.
- The demo's comment on the issue is headed by `DEMO`, declared in
  `sclaude/lib/github/issue_comments.py` and imported by `skills/sdemo/demo.py`,
  which writes it only for sclaude (`SCLAUDE_SESSION`, set by
  `session_git_env` in `sclaude/lib/cycle/run.sh` and by `demo_refresh`).
  `sclaude/prompts/code.md` tells step 2 to run `/sdemo`, and again after
  remarks when `demo.py stale` says the code changed;
  `demo_refresh` in `sclaude/lib/ship/demo.sh` asks `demo.py stale` (exit 0 with
  `stale:` — record again) once the preview's regression is green, before
  `issue_qa_ready`, where `project_flow_mode qa` is not `auto` (a delta and
  the whole demo), or before the last `run_status` where it is or where the
  product has no preview (the whole demo), with `SCLAUDE_DEMO_STAGE`, which `stage` in demo.py reads into the
  history (`history.json` beside the demos, the feature's page written from
  it and served by `demo_file` at `/__sclaude/demo/<feature>/`); it starts a
  session with the
  skill (`demo.py replay` without claude); the videos go through
  `bin/sclaude-notify --video` and `gh issue comment --attach`;
  `tests/dev-login.py` runs the comment, `stale` and `replay`. The ref
  `refs/sclaude/demo/<label>` (`DEMO_REF` in demo.py) holds the last full
  demo's tree and is deleted by `remove_worktree` in
  `sclaude/lib/tree/worktree.sh` once the tree is gone; `TEXT_ONLY` in demo.py is
  what `bin/sclaude-notify` says when the videos were refused and the text
  went, `SENT` the line `--ids` starts with: the message ids demo.py
  keeps in the history (`messages`), which a later full demo hands to
  `sclaude-notify --delete` (`withdraw_old`), and `STAYED` the line
  `--delete` names what stayed with, which `withdraw_old` keeps to try
  again, and `LEFT` what Telegram will never delete. `tests/dev-login.py`
  checks all five. `demo_refresh` holds what
  its session plays with `SCLAUDE_DEMO_HOLD=1` (read by `cmd_play`) and
  publishes its last delta and last full recording (none after `keep`) with
  `demo.py publish`, which clears their `held` mark, picked from
  `history.json` by `sclaude/lib/ship/demo_refresh.py`, which also reads the
  `kept` entry `demo.py keep` writes and the session's `findings.md` there;
  `tests/demo-refresh.py` runs both sides.

  How far a recording got is the player's `progress: {json}` lines
  (`progress` in `skills/sdemo/play.mjs`), which `play_watched` in demo.py
  (`PROGRESS`) keeps in the feature's state as `demo_progress` (in
  `state_schema.py`), cleared when the player ends; it is read by
  `demo_progress.py` in `sclaude/lib/ship` — which `demo_refresh` pipes the
  session's `--output-format stream-json` events into — and by
  `demo_progress` in `statusline.py`. `tests/demo-progress.py` runs each
  side.

  <!-- Added by Claude on 2026-11-10 at the user's request: a demo recorded
  with nobody watching showed nothing for up to forty minutes. -->

  A part's demo, recorded between two parts by `demo_part` in
  `sclaude/lib/ship/demo.sh` (called by `parts_built`), hands demo.py
  `SCLAUDE_DEMO_PART` and `SCLAUDE_DEMO_BASE` (`part_of` and `remember`),
  which keep the entry's `part`; `demo.py parts` (`part_demos`) lists them for
  the whole feature's demo, which `<if:parts-built>` in `code.md` starts
  from; `kind_name` in `sclaude/lib/ship/demo_progress.py` reads
  `SCLAUDE_DEMO_PART` too, to say the recording's progress as that part's;
  `SCLAUDE_ABOUT_PART` names the part of its run to `session_runs` in
  `state.sh`, the state having moved on to the next part, and its `about`
  (`part <n>`) is what `demo_name` in `state_file.py` names it by, for the
  issue (`issue_sync.sh`) and the map (`process_history.py`) alike; whether
  it reached Telegram is `demo_refresh.py sent`, reading the history's
  `messages`, which `keep_messages` writes only for ids sclaude-notify gave
  back, and `unsent`, the reason `publish` keeps when none came.
  `tests/demo-parts.py` runs each side.

  <!-- Added by Claude on 2026-11-10 at the user's request: a part is shown
  as soon as it is built, so that a remark reaches the next part early. -->

  <!-- Added by Claude on 2026-11-03, with the refresh held and kept, at the
  user's request after a retrospective: a name changed on one side alone
  would publish every try again, or none. -->

  <!-- Added by Claude on 2026-10-31 with the recorded demo of /sdemo; the
  issue comment and the steps' demo on 2026-11-01. -->

- A moment of a demo's video in a page's address,
  `#v=<video>&t=<s>&p=<x>,<y>&u=<path>` (`u` from each video's `data-pages`,
  the steps' recorded `url`; `v` is `s<n>` on a demo's page, `<demo id>.<n>`
  on the feature's page — `data-v` in `player.html` and `grid` in
  `write_feature_page`), is written
  by `skills/sdemo/deeplink.js` — inlined by play.mjs at `/*DEEPLINK*/` and
  by `deeplink_script` in demo.py — and read by `link_moment` for `demo.py at`,
  which `skills/sdemo/SKILL.md` and `sclaude/prompts/_demo-link.md` (included
  by `code.md` and `review.md`, so step 2 and every fix session) tell a
  session to run on such a link; `tests/dev-login.py` checks each side.
  The strip of steps under each video is drawn by deeplink.js from the
  video's `data-steps` (`[t, text, ok, look]`), written by `player.html` and
  by `steps_strip` in demo.py for the feature's page; `tests/dev-login.py`
  checks the three name it alike.

  <!-- Added by Claude on 2026-11-11 at the user's request: a remark about a
  demo names the second and the place in the frame it is about. -->

- Every state field the shell names — `state_get`, `state_set`, a
  `state_snapshot`'s `${snap[...]}` — is listed in
  `sclaude/lib/core/state_schema.py`, with its meaning; `tests/state-file.py`
  fails on one missing there and on an entry nothing names. A field added to
  the code goes into the schema in the same change.

  <!-- Added by Claude on 2026-11-05 with the state's schema: a mistyped
  field reads as "not set", without an error. -->

- Every file kept in a feature's `.sclaude/local/feature/` is listed in
  `sclaude/lib/core/feature_files.py` with what it is for;
  `tests/feature-files.py` fails on a name the code writes out in full
  (`.sclaude/local/feature/<name>`) that is not there, and on an entry
  nothing names. A file added goes there in the same change.

- `.sclaude/local/feature/review-fallback` — a feature whose review could not
  run on GitHub and moved to this machine — is written by
  `review_fallback_set`/`review_fallback_inherit` in
  `sclaude/lib/review/review_round.sh` and read by `project_review_mode` in
  `sclaude/lib/core/project.sh` and `FALLBACK_FILE` in
  `sclaude/lib/review/pr_context.py`; `MINUTES`, `RUNNER` and the `QUOTA_*`
  patterns there read the job's annotations and log for why. The setting `github-local`
  that allows the move is in `CHOICES` (`config_menu.py`), read by
  `project_review_setting` and `review_mode`, and drawn by the map
  (`NEEDS`, `setting` in `process_config.py`). `tests/parallel.py` runs
  both sides. Renamed on one side alone, the pass runs here while the
  verdict still counts the red review job in Actions.

  <!-- Added by Claude on 2026-11-10 at the user's request: the review moves
  to this machine when GitHub's runs out of Claude quota or Actions minutes. -->

- The review's map (`sclaude/lib/review/review_map.py`) reads the journal
  by `JOURNAL` in `local_review.py`, the review blocks' cut by
  `FEATURE_BLOCKS` in `review_blocks.py`, the person's threads by `YOURS_FILE`
  (a night's among them, not told apart), the declines by `decline_of`, `review-reversals` as
  `reversals_file` in `review_round.sh` names it, and the history's `ask
  answered` rows `ask_log` writes; `bin/sclaude-proxy` runs it for
  `/__sclaude/flow/review`, which `process_review.js` asks; the player's
  `pl-step` event (`process_play.js`) and `reviewMap.live` in
  `process_live.js` say which place is in view. `tests/review-map.py` runs
  each side. Renamed on one side alone, the map comes up empty or never
  shows.

  <!-- Added by Claude on 2026-11-13 at the user's request, with the
  review's map under the review step. -->

- Step 4's checklist before the first edit in `sclaude/prompts/review.md`
  reads keys `render_prompt.py` derives from where the gathered text went
  (`placed`): `<block>-shown`, `<block>-in-file` (the path `SPILL` writes,
  which the prompt names for `user-request`) and `<block>-inline`, and
  `PR_FILES`' `pr-threads-file`/`pr-resolved-file`, set when the snapshot
  names `pr_context.py`'s `threads.md`/`resolved.md` (`PR_DIR`);
  `tests/render.py` renders each case and checks the paths agree. A path
  changed on one side alone leaves the session told to read a file that is
  not where it looks, or not told at all.

  <!-- Added by Claude on 2026-11-19 at the user's request: a fix session
  edited a file without reading its resolved threads, which the snapshot
  had pointed to only from among its data. -->

- `CONTEXT_FILE` in `statusline.py` (`/tmp/claude-statusline-context-<session>`)
  is read by `review_context` in `sclaude/lib/review/review_round.sh`, which decides by it
  whether a review round stays in the same session; `tests/review-round.py`
  runs both sides.
- `.sclaude/local/feature/review-reversals` is named by `reversals_file` in
  `review_round.sh` and spelled out in `sclaude/prompts/review.md`;
  `tests/review-round.py` checks the two agree.

- Step 2's closing question — the header `Accept work`, the option `Accept`
  and the marker word `accepted` — is spelled out in `sclaude/prompts/code.md`
  and read by `ACCEPT_HEADER`/`ACCEPT_LABEL` in `sclaude/lib/cycle/session_end.py`
  (`code_accepted` in `session_watch.sh`) and the watcher's short grace in
  `session_watch_start`; `tests/code-accept.py` checks the sides agree.
  Reworded on one side alone, sclaude asks again in its terminal, or a
  session closes on half a report.

  <!-- Added by Claude on 2026-10-31 with step 2 accepted in its own dialog. -->

- `as on r<id>`, the reply `sclaude/prompts/review.md` asks for when a
  declined thread repeats an earlier one, is read by `CITED` in
  `sclaude/lib/review/review_report.py`, which `cites` in `review_map.py`
  uses too for the review map's repeat arcs; `tests/review-report.py`
  checks both sides, `tests/review-map.py` the map's.

  <!-- The two entries above were added by Claude, not asked for line by line:
  they came with the parallel-features fixes of 2026-10-09, so that a later
  edit to one side does not silently break the other. -->

- `CHECKS_VERDICTS` in `sclaude/lib/review/pr_context.py` — the exit codes and first
  words of the verdict line `sclaude checks` prints — is listed in `sclaude/prompts/review.md`,
  which tells step 4 what each one means; `tests/checks-wait.py` checks the two
  agree.

  <!-- Added by Claude on 2026-10-14, as the plan for the bounded step 4 wait
  asked: the prompt acts on the codes, so a code changed on one side alone
  would send a session the wrong way without an error. -->

- `DONE` in `sclaude/lib/review/local_review.py` (`REVIEW: complete`) is the
  line a review's answer must end with once its `code-review` skill and every
  agent it started are done: `local_review_prompt` in `local_review.sh` and
  `skills/sreview/SKILL.md` ask for it, and `record` refuses an answer
  without it, so a session that hands back an interim "FINDINGS: 0" does not
  record a head as clean; `tests/local-review.py` checks the prompt names it.

- `review-checked`, which `cmd_checks` writes as it returns, is what
  `review_pane_keys` in `local_review.sh` prints the report by;
  `tests/local-review.py` runs it.

- `MINOR_MARK` in `sclaude/lib/review/pr_context.py` (`<!-- sclaude:minor
  nit -->`, `… pre-existing -->`) opens a minor finding: `post` in
  `local_review.py` writes it from the severity the local review's heading
  carries (`SEVERITY`, asked by `local_review_prompt`), the prompt of
  `sclaude/templates/claude-code-review.yml` has the review write it, `minor_of`
  reads it back (`brief` counts them), `sclaude/prompts/review.md` names both
  lines for the fix session to weigh a finding by, and `docs/setup.md` spells
  the marks out for products. `tests/review-contract.py`,
  `tests/local-review.py` and `tests/parts.py` check each side. Reworded on one
  side alone, every finding weighs as important again.

  <!-- Added by Claude on 2026-11-24 at the user's request: /code-review marks
  findings by severity since Claude Code 2.1.328. -->

- `LOCAL_SIGNATURE` in `sclaude/lib/review/pr_context.py` ends every finding and
  reply a review run on this machine posts (`local_review.py`), and is how
  `review_state` tells them from what the person wrote under the same
  account; `tests/review-skip.py` and `tests/local-review.py` check both
  sides. `sclaude/prompts/review.md` spells it out for the night check of a
  minor thread, which takes only a thread whose every comment is a bot's
  or ends with it; `tests/review-report.py` checks the prompt names it.
  `STILL_OPEN_PREFIX` beside it begins the local review's reply on a thread
  fixed in part (`OPEN:` in its answer, `STILL` in `local_review.py`); the
  prompts that ask for it are `local_review_prompt` and
  `local_review_verify_prompt` in `local_review.sh` and `prompt` in
  `local_review.py`, `sclaude/prompts/review.md` names it for the fix session
  and the night check, and `review_map.py` and `review_report.py` keep it out
  of fixes and cited threads; `tests/local-review.py` checks the parse, the
  reply and the prompts. `review-rounds.jsonl`, the review's one journal wherever it
  ran, is named by `review_journal` in `local_review.sh`, `JOURNAL` in
  `local_review.py` (whose `github_runs` adds the workflow's runs, `source:
  github`), `LOCAL_JOURNAL` in `process_history.py` and `review_pass_rows` in
  `issue_sync.sh`; the report reads its rounds from it alone, and the map and
  the issue price each local pass by its `session`, the unrecorded ones
  (`spent`) included; `tests/local-review-report.py` reads what the other
  side wrote.

  <!-- Extended by Claude on 2026-11-04 at the user's request: the review
  passes are priced in the report and on the process map from the journal. -->

  <!-- Extended by Claude on 2026-11-06 at the user's request, in a
  retrospective: a night session resolves a minor finding of the review's own
  after reading the thread fresh, and the prompt names the signature. -->



  <!-- Added by Claude on 2026-10-15 with the `review` key, so that a change to
  one side does not silently turn the review's words into a person's. -->

- `review-said` in a feature's channel — the review's keys pressed in its
  topic — is written by `SAID_FILE` in `keepawake/review_keys.py` and taken by
  `review_said_take` (`REVIEW_SAID_FILE`) in `sclaude/lib/review/local_review.sh`;
  the buttons go on the lines `phase_words` in `steps.sh` prints for a local
  review pass and a fix session starting, which `PASS_START` and
  `SESSION_START` there match. `tests/notices.py` runs both sides on
  `phase_line`'s own output, `tests/local-review.py` a stop from the phone.

  <!-- Added by Claude on 2026-10-24 with the review's keys in Telegram: a
  word or a start line changed on one side alone would leave the buttons
  doing nothing, or missing. -->

- The workshop's record, `.sclaude/local/instruments.json` beside the
  workshop (`workshop_record` in `sclaude/lib/improve/workshop.sh`), lists in
  `approved` the sessions that may write there; `sclaude/lib/improve/workshop.py`
  writes it and `approved` in `sclaude/hooks/write-guard.py` reads it, and
  `--workshop DIR` names the record as `DIR.json`. `tests/write-guard.py` and
  `tests/workshop.py` check each side.
- `sclaude core-open` is refused a step's session and let through for the
  reviews by `core_open_refused` and `CORE_OPEN_FREE` (`--step friction`) in
  `sclaude/hooks/forbidden-commands.py`, and refused step 1 with core-ready
  and core-send by `SUBCOMMANDS["sclaude"]` in `no-code-in-planning.py`
  (`SCLAUDE_REASON`); `core_send_refused` refuses core-send at every other
  step. Only the retrospective's prompt and
  the friction and deferred reviews' carry `prompts/_workshop.md`
  (`workshop_rules` in `workshop.sh`, `render_prompt` in `prompt.sh`), and the
  process map's W follows the prompts. `tests/hooks.py` and
  `tests/process.py` check each side.
- The workshops' places, `workshop_dir` in `workshop.sh` and
  `workbench_dir` in `workbench.sh`, are named by their shapes in
  `WORKSHOP_TAIL` and `WORKBENCH_HEAD` in `sclaude/lib/improve/local_branches.py`,
  which leaves them out of the worktrees it names as left behind;
  `tests/local-branches.py` checks the sides agree. Renamed on one side
  alone, the start and `sclaude doctor` offer to remove a live workshop.
- sreview's mark of a finished run, `$S/branches/<branch>.reviewed` holding
  the head it finished on, is written by `skills/sreview/SKILL.md` ("Report")
  and read by `workshop_sreview_mark` in `workshop.sh` before `core-ready`
  lets a maintainer's change go out; `tests/workshop.py` reads it.
- `WORKSHOP_PHONE_MAX` in `workshop.sh` stays under `ASK_CONTEXT_MAX` in
  `keepawake/asks.py`, which clips a question's context in the middle: a
  leak question longer than that is asked at the terminal alone, so that a
  "yes" from the phone never covers lines it did not show.
- `<workshop-rules>` in `sclaude/prompts/_friction-body.md` and
  `friction-deferred.md` is filled by `run_friction` in `sclaude/lib/improve/friction.sh`
  and `cmd_deferred` in `sclaude/lib/improve/deferred.sh`; `<block:workshop>` in the
  step and retrospective prompts by `render_prompt` in `prompt.sh`.

  <!-- Added by Claude on 2026-10-26 with the workshop: a name changed on one
  side alone would leave a session unable to write where it was let, or a
  maintainer's change published unreviewed. -->

- The `**Committing.**` lead in `sclaude/prompts/_friction-body.md` is what
  the endings of `friction.md` and `friction-fix.md` send the session to by
  name; `tests/regression.py` checks the lead and that both name it below
  `<body>`.

  <!-- Added by Claude on 2026-10-30 during review of the change that put the
  friction commits' footer exception there: renamed on one side alone, the
  endings would point at nothing. -->

- The process map, `sclaude/lib/flow/process.py` and its parts
  (`process_*.py`, listed in `PARTS`), names every command
  `bin/sclaude` dispatches (`COMMANDS`), every verb of the action list in
  `sclaude/lib/commands/actions.sh`, the steps as `STEPS` and `cycle_number` number
  them, and reads `state.json`'s fields to say where a feature stands
  (`position`, called by `cmd_flow`); `bin/sclaude-proxy` serves it at
  `/__sclaude/flow`, the Mini App opens it through the gate (`FLOW_PREFIX`,
  `map_button` in `keepawake/phone_access.py`), and
  `docs/presentations/bpmn_diagrams.html` is built from it.
  `tests/process.py` checks each side and fails on a stale built page: a
  command, a step or a way back added to the code goes on the map in the
  same change.

  <!-- Added by Claude on 2026-10-26 with the process map: a map that
  disagrees with the code is worse than none. -->

- A feature's history, `.sclaude/local/feature/history.jsonl` beside its
  state, is written by `session_runs` and `history_add` in
  `sclaude/lib/core/state.sh` and read by `HISTORY_FILE`/`history` in
  `sclaude/lib/flow/process_history.py`, which knows the `what` and `op` words the
  writers use (`regression.<stage>`, `fix.<stage>`, `qa in`, `workshop
  main`, `ask answered` from `ask_log` in `io.sh`, `command` from
  `history_command`…); a word changed on one side alone drops that place
  from the played history, or an input from its count, without an error.
  `tests/process.py` runs both sides. An `edge` row (`history_edge`) names
  two places of a map by their ids in `process_model.py`: the test fails on
  a pair no map draws, and on an arrow of a map in `RECORDED` that no code
  writes and `UNWRITTEN` does not explain.

  <!-- Added by Claude on 2026-10-28 with the played history of a feature. -->

- The DORA page, `.sclaude/local/dora/index.html` in the product's main
  checkout, is written by `DIR`/`PAGE` in `sclaude/lib/metrics/dora_store.py` and served by
  `DORA_PAGE` in `bin/sclaude-proxy`; `tests/dora.py` and `tests/proxy.py`
  check each side. dora.py finds rollbacks by the heading and the marker
  `rollback_incident` in `sclaude/lib/ship/rollback.sh` writes (`ROLLBACK_HEADING`
  in dora_sources.py, `ROLLBACK` in `issue_comments.py`); reword that comment and failures stop being counted. The page
  also reads the names `session_label` in `sclaude/lib/core/steps.sh` gives a
  session (`step_of` in `sclaude/lib/metrics/claude_usage.py`; `tests/session_names.py`
  feeds it every kind) and the columns of `review-context.log` that
  `review_context_log` in `review_round.sh` writes (`review_log` in
  `sclaude/lib/metrics/dev_quality.py`; `tests/metrics-page.py`).

  <!-- Added by Claude on 2026-10-27 with the DORA page: a path or a heading
  changed on one side alone leaves the page missing or every failure unseen. -->

- `night.py active` (`skills/isleep/night.py`) is what `review_go_on` in
  `sclaude/lib/review/local_review.sh` asks, under `sleep_mode: auto`
  (`project_sleep_mode` in `sclaude/lib/core/project.sh`, `CHOICES` in
  `config_menu.py`), whether a night over every session is on; `tests/isleep.py` runs it and
  `tests/config-menu.py` the setting. Renamed on one side alone, the night's
  review rounds stop going on by themselves, without an error.
  `review_night_offer` in `sclaude/lib/review/review_gate.sh` asks `night.py active` too, and
  ends the night with `night.py off --away <why>` on the person's yes, so the session it
  opens asks rather than decides.
  `<if:away>` in `review.md` is set from `review_go_on` by `render_prompt`
  (`SCLAUDE_V_AWAY` in `prompt.sh`) for the session's first round, and each
  later round's opening says whether [g] is on (the `[g] is on`/`[g] is off`
  lines `run_step` adds in `run.sh`, which `review.md` refers to): under it a
  question the fix session would ask takes the night's path instead;
  `tests/parts.py` checks both sides.

  <!-- Added by Claude on 2026-10-31 with sleep_mode, at the user's word. -->

- A night puts a Windows host to sleep once everything on the machine waits
  (`why_awake` and `watch` in `skills/isleep/night.py`). It tells a sclaude
  run that waits from one at work by sclaude's own names: the run's pid
  first in `SCLAUDE_RUN` (`<pid>.<time>`, exported by `bin/sclaude` and
  carried into a session's tab by `pane.sh`), the channel `ASK_DIR`, and the
  `pid` of a question's `ask.json` (`ask_publish` in
  `sclaude/lib/core/io.sh`), and a run with no process of its own running,
  in bash's `read` at its terminal (`ask_once` in `ui.sh`); a command a session runs by Claude Code's own
  marks (`CC_MARKS`). `tests/isleep.py` plays the shapes. Changed on one side
  alone, the machine stays on all night, or sleeps while sclaude works.

  <!-- Added by Claude on 2026-12-17 at the user's request: the laptop
  sleeps when the night's work only waits for the person. -->

- The machine's settings, `sclaude.update` (`auto`, `notify`, `off`),
  `sclaude.contribute` (`send`, `ask`, `off`) and `sclaude.leaks` (`ask`,
  `auto`, `off`) in the checkout's git config, are read by
  `update_mode`/`contribute_mode`/`leaks_mode` in `sclaude/lib/core/developer.sh` and
  written by `install.sh` (`--update=`, `--contribute=`, `--leaks=`, its questions) and
  `update_mode_choose`; unset is `ask` on both sides. `tests/install.py`
  checks what the installer writes, `tests/sync.py` and `tests/workshop.py`
  what is read. A word changed on one side alone leaves a machine taking or
  sending what its person said not to, or asking at every start.

  <!-- Added by Claude on 2026-11-03 at the user's request: a newcomer's
  machine neither takes the public main nor sends to it unasked. -->

- The project settings `ship` (`ask`, `auto`, `off`), `previewRegression` and
  `prodRegression` (`full`, `smoke`, `none`), `demo` (`on`, `off`, read by
  `project_demo_mode`, which `<if:demo>` in `sclaude/prompts/code.md` and
  `demo_refresh` in `demo.sh` follow) and `simplify` (`on`, `off`, read by
  `project_simplify_mode` for `<if:simplify>` in `code.md` and for
  `review_polish_due`, the polish round's `<if:polish>` in `review.md`) are
  listed in `CHOICES` in
  `sclaude/lib/core/config_menu.py`, explained in `sclaude/config.example.json`,
  explained for users in `docs/config.md` (every key of the config: a key
  the example, its README or a `project_get` names, and every value in
  `CHOICES`, or `tests/user-docs.py` fails), read by
  `project_ship_mode`/`project_stage_regression` in
  `sclaude/lib/core/project.sh` and by `setting` in `sclaude/lib/flow/process_config.py`. The
  part name `smoke` is treated as `e2e` by `regression_command` and is what
  `sclaude/prompts/code.md` tells step 2 to tag for. `tests/project.py`,
  `tests/regression.py`, `tests/merge.py` and `tests/process.py` check each
  side. A word changed on one side alone ships what was set to be asked, or
  runs a suite the map says is gone.
  `demoVoice` (`on`, `off`) is in `CHOICES` and the example too, and read by
  `voice_on` in `skills/sdemo/demo.py`, which passes `--voice` to play.mjs
  (`startVoice`/`trackArgs` in `skills/sdemo/voice.mjs`, which runs
  `voice.py serve` and speaks its JSON lines); `tests/demo-voice.py` checks
  each side. `spokenFor` there is measured on voice.py's `SPEED`: change one,
  measure the other again, or steps are held too short or too long.
  A choice set from `sclaude config` or the bot is this machine's, in
  `.sclaude/local/config.json` beside the committed file (`local_path`,
  `overrides` in `config_menu.py`), and is read first by `project_get`,
  `review_mode` in `pr_context.py`, `config_of` in `process_config.py`,
  `voice_on` in `skills/sdemo/demo.py` and `team_mode` in `dora_team.py`; `tests/config-menu.py` checks the writer
  and `project_get`. A reader that skips it acts on the project's
  recommendation while the screen shows the person's choice.

  <!-- Added by Claude on 2026-11-03 at the user's request, with the deploy
  settings. -->

- `sclaude new`'s options (`--issue`, `--blocked-ok`, `--create-issue`,
  `--no-issue`; `new_from_args` in `sclaude/lib/commands/start.sh`) and `sclaude config set` are
  what the bot's menu runs (`new_start` in `keepawake/webmenu.py`, `config_set`
  in `keepawake/project_config.py`); `tests/new-feature.py` and
  `tests/config-menu.py` check sclaude's side, `tests/webmenu.py` the bot's.

  <!-- Added by Claude on 2026-10-24 with the new-feature picker and the config
  in the Mini App: an option renamed on one side would start a feature that
  asks again, or dies, with nobody at the terminal. -->

## Public repository, private projects

This repository is public (personalautomation/SClaude). The projects sclaude
drives are not. So no session sclaude runs changes this checkout, and none
pushes it on its own (the workshop opened by hand, below, publishes on the
person's word): the live checkout is read-only to every one of them
(`sclaude_guard_args` in `sclaude/lib/core/steps.sh`, `sclaude/hooks/write-guard.py
--readonly`), and a push from it or from a worktree of it is refused
(`OWN_CHECKOUT` in `sclaude/hooks/forbidden-commands.py`). A step's
session that runs into something to fix in sclaude logs it in the friction
log; the retrospective and the friction and deferred reviews fix sclaude, in
the tree's workshop, a worktree of this checkout at
`.sclaude/local/instruments` (`sclaude/lib/improve/workshop.sh`):

- `sclaude core-open` lets such a session write there, without a question:
  they start in plan mode, so the approved plan is the yes; a step's session
  is refused it, and the refusal reaches the friction log too;

  <!-- Changed by Claude on 2026-10-29 at the user's decision: only the
  retrospective and the friction and deferred reviews change sclaude; a
  step's session logs what got in its way, and its friction review fixes
  it. Before, a step's session could open the workshop at the person's yes. -->
- it commits there and reviews its change — `/sreview` for a maintainer of
  sclaude (`MAINTAINERS`), whatever review they choose for anybody else — and
  runs `sclaude core-ready`;
- when the session ends, sclaude publishes it: a check for the product's
  details (`leaks` in `sclaude/lib/improve/workshop.py`), which asks the person on a
  hit, the tests the change touches, then `main` for a maintainer, squashed
  into one commit, or one pull request per tree for anybody else. A change
  left unfinished is not published, and its session is offered back.

The one session that publishes sclaude itself is the workshop the person
opens by hand — `sclaude workshop`, the bot's 🛠 button
(`sclaude/lib/improve/workbench.sh`): it works in a worktree of this checkout
beside it, with the live checkout read-only and without the hook that
refuses a push from a worktree of it (`OWN_CHECKOUT`), and its prompt
(`sclaude/prompts/workbench.md`) has it review the change and push it — or
open its pull request — only on the person's word. It is about no product,
so nothing a product's session saw is in it unless the person puts it there.

<!-- Added by Claude on 2026-11-05 at the user's request: a button that
opens a session to change sclaude, picked up over Remote Control. -->

Whoever commits here, by hand or from a workshop, still works from what they
saw in a product, so nothing committed here names a project's details: no
project names, no pull-request, issue or feature numbers, no file paths,
tables, services or infrastructure of a product. Describe a problem in the
orchestrator's own terms. What belongs to a project's story goes to that
project.

Data about projects that sclaude collects stays with the project: the
deferred friction and the session rules in the product's `.sclaude/`
(`sclaude/lib/improve/deferred.sh`, `sclaude/lib/improve/policy.py`), and terminal recordings
in its `.sclaude/local/`, which git and every Vercel upload are kept out of
(`sclaude/lib/core/scratch.sh`).

## Nothing in sclaude knows one product

sclaude drives products it has never seen, so its code, prompts and hooks
assume nothing about a product's data, schema, stack, scripts, files or
routes: no table read to decide something, no `npm run …` or framework
command typed into a prompt, no product file named in a message. What a
product does is a key in its `.sclaude/config.json` (documented in
`sclaude/config.example.json`), with today's common value as the preset when
the key is absent — a product's trees take a new key only when its branch
merges, and sclaude's change reaches every tree at once. What only one product
needs (its routes, its own scripts, a habit) goes into that product's
`.sclaude/team/` — a prompt addition, a policy entry — not here. Behaviour
that belongs to an integration (Supabase, Vercel) runs only where the
integration is on (`rule_on`, `integrations`), and the commands it runs are
the ones the product's config names.

<!-- Added by Claude on 2026-11-10 at the user's request, after a friction
review found sclaude telling sessions one stack's commands and deciding
things from a product's tables. -->

## Who commits the orchestrator to main

`MAINTAINERS` lists the git addresses allowed to commit sclaude's core straight
to `main`. Everybody else proposes a change on `dev/<name>` (the name comes
from `developer_name` in `sclaude/lib/core/developer.sh`), which reaches `main`
through a pull request. The same holds for what a session made in a workshop:
sclaude sends a maintainer's to `main` and anybody else's as a pull request
from the workshop's own `dev/<name>-<time>` branch.

With `MAINTAINERS` absent everybody is a maintainer, which is what a copy used
by one person wants.

## Commit messages

English, like everything else in this repository — the rule above has no
exception for commit messages. Conventional Commits subject, a body explaining
*why*, and an unbroken trailer block at the end. `githooks/commit-msg` refuses
a message whose trailer block is broken.

A release's notes are the messages of the commits it holds, trailers off
(`.github/release.py`), and the site gives each release a page: write the body
so a user of sclaude can read it, and make a pushed feature's subject
`feat(...)`, which is what makes it a minor version.

## Releases

No workflow makes a release: a token that may create a tag, kept in the
repository's secrets, would reach a workflow on any branch a collaborator
pushes. The session that pushes `main` decides instead, with the
maintainer's own `gh` (only an admin may create a tag):

- after the push, run `python3 .github/release.py pending`; nothing printed,
  nothing to release;
- release (`python3 .github/release.py publish --vault-key <key>`) when it
  holds a `feat`, or fixes a user would notice; leave a few small fixes for
  the next push, which takes them in. Every release carries the vault's
  signed archive, so without the signing key `publish` stops before tagging;
  the passphrase is the maintainer's to type;
- say the decision in the report: the version released, or what waits and
  since which tag.

What sclaude pushes to `main` from a maintainer's workshop is not released
then: it waits for the next session that pushes by hand, whose `pending`
takes it in.

The site rebuilds a release's page when it is published.

## Where things live in sclaude/lib

`sclaude/lib` keeps its modules in folders by what they do — `core`,
`cycle`, `commands`, `review`, `github`, `ship`, `tree`, `improve`,
`metrics`, `flow` (`docs/sclaude.md` says what each holds). Shell and Python
for one job sit side by side. A new module goes into the folder of its job;
bin/sclaude sources a shell module by `<folder>/<name>`, and a Python module
that imports another starts with the two lines every entry point has:

```python
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import _path  # every folder of sclaude/lib on the path
```

Names stay unique across the folders and clear of the standard library's;
`tests/paths.py` checks it.

## Linux and macOS

sclaude runs on Linux, WSL and macOS. On a Mac it runs with Homebrew's bash 5
and GNU tools ahead of the system's: every bash entry point (`bin/sclaude`,
`sclaude-watch`, `sclaude-notify`, `chrome-debug`, `keepawake`, `githooks/commit-msg`,
`install.sh`) sources `sclaude/lib/core/macos.sh` first, which puts them on
`PATH` and re-executes under bash 5. So GNU spellings (`sed -i`, `stat -c`,
`date -d`, `timeout`, `setsid`, `flock`) stay as they are; a new bash entry
point takes the same two lines.

What GNU on `PATH` does not give a Mac goes through one place:

- other processes and their ports — `/proc`, `ss` — through
  `sclaude/lib/core/procinfo.sh` and `procinfo.py` (`ps` and `lsof`
  on macOS, the kernel for a process's environment, the HID system
  for the keyboard's idle time); `tests/procinfo.py` fails on a `/proc` read
  or an `ss` run anywhere else in sclaude and in keepawake's scripts. The
  bot's Python modules keep their own reads, macOS's beside each;
- the units — systemd on Linux, launchd agents on macOS (`launchd/*.plist`,
  `sclaude/lib/core/launchd.sh`), written by `install.sh` and refreshed by
  `units_refresh`; `SCLAUDE_OS` (`linux`, `macos`) overrides the system for
  `tests/install.py` and `tests/units.py`, which run each side anywhere;
- `script`, whose flags differ (`term_record` in `terminal.sh`;
  `benchlib.on_terminal` and `under_terminal` for the benches).

Run the benches through `tests/run` on a Mac: it gives them the same `PATH`
and a temporary directory by its real path (`/private/var/…`, which git and
`pwd` answer with).

## Tests

`python3 tests/<name>.py` — each file is standalone and exits non-zero on
failure. `tests/run` runs several side by side, the longest first (the times
of the last run are kept in the git directory), with stdin closed, and prints
the output of the ones that fail. It runs them niced, and on half the cores
while a feature's regression holds the machine's queue, so a product's e2e
beside it do not fail on timeouts. Every bench counts its checks through
`tests/lib/tally.py` (`check`, `check_true`, `fail`, `finish`), which names
the failed ones at the end and sets the exit code, rather than keep its own
count; a new one does too. Three keep their own: `tests/hooks.py`, whose
cases say a hook's verdict in four fields, and `tests/lint.py` and
`tests/site-mobile.py`, which report an outside tool's scan rather than
checks.

Before a commit, run the tests that touch what changed: every test file that
names a changed file (a test sources or runs the modules it guards by name).
A commit does not need the whole suite:

```bash
tests/run --changed
```

Run them all before a push, which is what reaches every machine (auto-sync
from `main`) — about two minutes in parallel, twelve one after another; a
push that changes the site alone, or sclaude alone and none of the files
the site is built from (`SITE_SOURCES`), runs that side's set instead
(below):

```bash
tests/run
```

The site is a test set of its own (`SITE` in `tests/run`): `--changed` on a
change to `site/` or to the pages in `docs/` runs the site's benches and the
benches that name the changed file by its path, and a change to sclaude runs
the site's own benches only where the site is built from it
(`SITE_SOURCES`). The sets whole: `tests/run --site`, `tests/run --sclaude`.
`tests/site-mobile.py` opens every page at phone widths in a headless
Chromium, and passes saying so where Playwright is not installed.

The benches build their own temporary worlds and share nothing, which is what
lets them run together; a new one keeps to that — no fixed port it listens on,
no fixed path outside its own temporary directory.

**A test that is red without your change is still yours to fix when the
session that broke it is gone.** Red alone on the base or in the live
checkout, or red only when the suite runs in parallel, counts. First find
whose it is: the test's `git log` (the `Claude-Session:` trailer), the
sessions running now (`ListAgents`) and the features sclaude has in work.
One still running gets the failure and its output with `SendMessage`, and
you agree who fixes it. Nobody left to ask: fix it yourself, in a commit of
its own, and say so in the report. "Not mine" without that look leaves the
suite red for every session after you.

<!-- Added by Claude on 2026-11-03 at the user's word, after two tests red
only under the parallel run were passed over as nobody's. -->

## The README, the wiki and the guides before a push

Before every push, bring the user documentation up to date with what the push
carries: a new command, key, switch or behaviour a user meets goes in, and one
that changed or went away is corrected there. Read the commits being pushed
(`git log origin/main..HEAD`) against it, and commit the update in the same
push. A push with nothing a user would notice needs no edit, but the check is
still made.

The user documentation is in two layers. `README.md` is the front page: what
sclaude solves and why a team would adopt it, the decks, the process map and
the video, who it fits, a three-line start, and the table of the guides. It
names nothing technical beyond that — no command reference, no settings, no
paths. How to use the tools is in the guides it lists: `docs/setup.md`
(environment, installation), `docs/sclaude-guide.md` (the commands, a feature
start to finish), `docs/config.md` (every key of a product's config), `docs/troubleshooting.md` (a message seen and what to do), `docs/glossary.md`, `docs/cycle.md` (gates, refusals, rollback, metrics, the
decisions a product hands to sclaude), `docs/team.md`, `docs/privacy.md`,
`docs/tools.md` (the skills and the other tools) and
`docs/presentations/README.md`. A change a user meets goes into the guide that
describes it; the README changes when what sclaude offers changes — every new
feature of the tools does (below) — and then so does `docs/index.html` — the landing page GitHub Pages serves from
`docs/` on `main`, which tells the same story with the decks' material. How a
part works inside and why goes to `docs/sclaude.md` or `docs/keepawake.md`,
which are updated the same way when the push changes something they describe.

<!-- Changed by Claude on 2026-11-06 at the user's request: the README became
a front page that draws people in, and everything technical moved to the
guides under docs/. -->

The GitHub wiki is built from the same material: `wiki/pages/` holds its
front page, its concept pages and its sidebar, written by hand and kept in step
with the README the same way, and `python3 wiki/build.py` turns every guide and `docs/sclaude.md`/`docs/keepawake.md`
into its detailed pages, in the wiki's clone it keeps at `.git/wiki` of the
checkout (`own_clone`, cloned from origin's address on first use; a path
argument names another clone). A heading renamed in `docs/` renames a wiki page;
`tests/wiki.py` fails on a link of `wiki/pages/` left pointing at the old
name.

**A significant new feature of the tools updates the README and the wiki** —
one that changes what sclaude offers a team, not every `feat`: it is not done
until the README names what it gives and the wiki's concept page it belongs
to in `wiki/pages/` carries it (a page of its own, linked from Home and
`_Sidebar.md`, when it is a story of its own). A maintainer who pushes `main`
then rebuilds the wiki into its clone and pushes it; only collaborators can
edit the wiki. The rebuild's commit subject starts with `Rebuild from`
(`REBUILD` in `wiki/build.py`): the build fetches the clone, stops while it
is behind its remote (pull it first), lists the clone's commits after the
last such one — an edit made on GitHub — and stops, so the person reads them
before they are overwritten; `--overwrite` goes on once they have.

<!-- Added by Claude on 2026-11-17 at the user's request: wiki edits by
collaborators are watched at each rebuild, not overwritten unseen. -->

<!-- Added by Claude on 2026-11-17 at the user's request: a machine with no
wiki clone left the rebuild undone; the build now keeps its own. -->

<!-- Added by Claude on 2026-11-09 at the user's request: a significant new
feature of the tools updates the README and the wiki, not only the guides. -->

The process map is read the same way. A change to the cycle's path — a way
back, a hold, a gate's outcomes, a question asked, where a feature stands and
what the menu calls it, what happens to the issue — is checked against the
whole model in `sclaude/lib/flow/process.py` and its parts: every map's nodes, edges and
details, `POSITIONS`, the commands' places and `WHEN`, and `position`; the
map is corrected in the same push. A block, an arrow or a word that only
some configs run goes in `NEEDS`, `PASS` and `VARIANTS`, not into every
project's map. `tests/process.py` checks that the model
agrees with the code's names — commands, steps, the places `position` answers
— and that the built page is current, not what the map says: a block drawn in
the wrong place, or a way out never drawn, passes it.

A review of a change here — `/sreview`, or whatever review is used — reads
the README, the guides, the docs and the process map against the change as part of it: a
place they no longer describe the code is a finding.
A change to the site is also read against `site/README.md`, "What a review
of a site change checks": phone widths, the three copies of the nav and the
footer, rule order, the search limits, robots.txt.

<!-- Both paragraphs above were added by Claude on 2026-10-29 at the user's
request ("if nothing in the instructions would update the process map, add
it"): the map drew the production hold between the review and the merge
check, with no way out, and no test or review could see it. -->

Shell files have no test runner of their own; check them with `bash -n`.
`tests/lint.py` runs ruff's pyflakes rules over the Python and shellcheck's
errors over the shell (both through `uvx`, skipped when it has not fetched
them); `tests/run --changed` takes it on any change but pages, stylesheets,
pictures and data (`NOT_CODE` in `tests/run`).
`tests/coverage` runs benches with every bash traced and says how much of
each long shell function they ran (`--show <function>` for the lines that
never did) — the first look before rewriting one.

## Editing shell scripts while they run

`bin/sclaude` and `bin/keepawake` are edited by sessions that are themselves
running them. bash reads a script lazily, by offset into an open descriptor, so
an in-place edit shifts everything the process has not read yet. Both files wrap
their bodies in `{ … }` so bash must parse to the closing brace before executing
anything, and end the block with `exit` so bash never reads past it — after
`}` it would resume at the old offset, now mid-line in a grown file. Keep both.

The same hazard is why `sclaude`'s body lives in `sclaude/lib/*/*.sh`: a module is
read whole at `source` time and is safe to edit afterwards.

## A trap when writing Python inside shell

Heredocs and `python3 -c '...'` blocks are single-quoted. An apostrophe in a
comment inside one closes the string literal and breaks the script. Write "the
menu's item" as "the item in the menu", or use a `<<'PY'` heredoc.
