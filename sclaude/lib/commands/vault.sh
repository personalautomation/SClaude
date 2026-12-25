#!/usr/bin/env bash
#
# `sclaude vault`: a product whose keys are in a vault or its GitHub Actions
# (`secrets.via`, secret_ops.py) — the vault's status and audit through the
# seam, and the root commands that install, update and fill it, printed for
# the person to run at a terminal: they take the person's password every
# time, and nothing sclaude runs may give it (vault/PLAN.md). The files they
# install come from sclaude's releases, which .github/release.py signs.
#
# Part of sclaude; pulled in with source from bin/sclaude.
# It does not run on its own.

VAULT_ADMIN_BIN="/opt/sclaude-vault/current/bin/vault-admin"
# sclaude's public repository, whose releases carry the vault's archive, its
# signature and the signer's public key (`vault_assets` in .github/release.py).
VAULT_RELEASES="personalautomation/SClaude"
VAULT_PATTERNS="--pattern 'sclaude-vault-*.tar.gz' --pattern 'sclaude-vault-*.tar.gz.sig' --pattern sclaude-vault-signer.pub"

# The lines a person runs, at a terminal on the vault's machine, to install
# or update the vault from the newest release that carries it, or carries
# the version given: the one a sealed store that did not open is sealed to.
vault_release_lines() {
  local how="$1" version="${2:-}" tag archive dir
  tag="$(gh api "repos/$VAULT_RELEASES/releases?per_page=100" \
          --jq '[.[] | select(.draft | not) | select(any(.assets[]; .name | endswith("'"${version:+sclaude-vault-$version}"'.tar.gz.sig")))][0].tag_name // empty' \
          2>/dev/null)"
  if [[ -n "$tag" ]]; then
    [[ -n "$version" ]] || version="$(gh api "repos/$VAULT_RELEASES/releases/tags/$tag" \
            --jq '.assets[].name | select(endswith(".tar.gz")) | ltrimstr("sclaude-vault-") | rtrimstr(".tar.gz")' \
            2>/dev/null | head -n1)"
  else
    say "gh found no release of sclaude that carries the vault's files${version:+ at $version}: see https://github.com/$VAULT_RELEASES/releases."
    tag="<tag>"
  fi
  version="${version:-<version>}"
  archive="sclaude-vault-$version.tar.gz"
  dir="~/sclaude-vault-$version"
  if [[ "$how" == update ]]; then
    say "A vault is updated by root, from the newest release that carries ${2:+version }${2:-it} ($tag). At a terminal on the vault's machine:"
    say "  gh release download $tag --repo $VAULT_RELEASES $VAULT_PATTERNS --clobber --dir $dir"
    say "  sudo $VAULT_ADMIN_BIN install $dir/$archive $dir/$archive.sig"
    say "It checks the signature against the key pinned at the first install and refuses an older version,"
    say "except the one a sealed store that did not open is sealed to."
    return 0
  fi
  say "The first install of the vault, at a terminal on its machine (Linux or macOS; not WSL), from $tag:"
  say "  gh release download $tag --repo $VAULT_RELEASES $VAULT_PATTERNS --clobber --dir $dir"
  say "  cd $dir && sha256sum $archive && ssh-keygen -lf sclaude-vault-signer.pub"
  say "Compare the hash and the fingerprint with the ones on https://sclaude.dev/releases/$tag.html, in a browser;"
  say "go on only if both match."
  # shellcheck disable=SC2016  # the lines are for the person's shell, unexpanded
  say '  d="$(mktemp -d)" && tar -xzf '"$archive"' -C "$d"'
  # shellcheck disable=SC2016
  say '  sudo /usr/bin/python3 -I "$d/vault_admin.py" init --signer sclaude-vault-signer.pub --sudo '"${USER:-<you>}"
  say "     (a vault host reached over ssh: leave out --sudo, and add each caller with vault-admin add-caller)"
  # shellcheck disable=SC2016
  say '  sudo /usr/bin/python3 -I "$d/vault_admin.py" install '"$archive $archive.sig"
}

cmd_vault() {
  local sub="${1:-status}"
  shift || true
  REPO="$(main_repo)" || die "not a git repository: $(pwd)"
  case "$sub" in
    status|audit)
      if ! secrets_via; then
        info "This product names no secrets.via: its keys are where they always were (docs/config.md, secrets)."
        return 0
      fi
      if [[ "$sub" == status ]]; then
        secret_op version || return
        [[ "$(python3 "$LIB/core/secret_ops.py" --way "$REPO" status 2>/dev/null)" == actions ]] && {
          info "The keys are in GitHub Actions: there is no vault to ask; $SELF doctor checks the workflow."
          return 0
        }
        secret_op status
      else
        secret_op audit "$@"
      fi ;;
    update)
      if secrets_via && [[ "$(python3 "$LIB/core/secret_ops.py" --way "$REPO" status 2>/dev/null)" == actions ]]; then
        info "The keys are in GitHub Actions, with no vault to update: a newer sclaude is SCLAUDE_REF in the product's sclaude-ship.yml moved to a newer release's commit, through a pull request (docs/setup.md)."
        return 0
      fi
      [[ "${1:-}" =~ ^([0-9]+\.[0-9]+\.[0-9]+)?$ ]] || die "vault update takes a version such as 0.1.1, or nothing for the newest"
      secrets_via && secret_op version
      echo ""
      vault_release_lines update "${1:-}" ;;
    init)
      vault_release_lines init
      say "Then name the vault in the product's config: \"secrets\": {\"vault\": \"<id>\", \"via\": \"sudo\"} (or \"ssh <user@host>\"),"
      say "and register the product with $SELF vault add." ;;
    add)
      # The policy is written where only this user can write, never into a
      # shared temporary directory, and one already there is kept: the
      # person may have filled it in.
      local dir policy
      dir="${XDG_CONFIG_HOME:-$HOME/.config}/sclaude/vault"
      (umask 077 && mkdir -p "$dir") && chmod 700 "$dir" || return 1
      policy="$dir/$(basename "$REPO").policy.json"
      if [[ -e "$policy" ]]; then
        say "The policy for this product is in $policy already (left as it is)."
      else
        (umask 077 && python3 "$LIB/core/secret_ops.py" --policy "$REPO" > "$policy") || return 1
        say "A starting policy for this product is in $policy."
      fi
      say "Fill in its targets' ids and its keys, then, at a terminal on the vault's machine:"
      say "  sudo $VAULT_ADMIN_BIN add $policy"
      say "It shows the policy it would install and asks you to type a confirmation, then each key's value."
      say "For a private repository, the read-only key the vault fetches production with:"
      say "  sudo $VAULT_ADMIN_BIN deploy-key <id>   (add what it prints to the repository's deploy keys, read-only)"
      say "This machine's ssh key, for a vault host (shown and confirmed the same way):"
      say "  sudo $VAULT_ADMIN_BIN add-caller <name> <public key file> --products <id>"
      say "An existing secrets file goes in with"
      say "  sudo $VAULT_ADMIN_BIN import <id> <file>   (then rotate every key in it: it was readable until now)" ;;
    *) die "usage: $SELF vault status|audit [--last N]|update [<version>]|init|add" ;;
  esac
}

# What doctor says for a product with secrets.via (doctor_project): the
# trusted side's answer, the logins on this machine that go past it, and the
# checkout's difference from what was published, as information.
doctor_vault() {
  local root="$1" level text todo
  while IFS=$'\t' read -r level text todo; do
    [[ -n "$level" ]] || continue
    case "$level" in
      ok)   doctor_ok "$text" ;;
      bad)  doctor_bad "$text" "${todo:+what to do: $todo}" ;;
      *)    doctor_warn "$text" "$todo" ;;
    esac
  done < <(python3 "$LIB/core/secret_ops.py" --doctor "$root" 2>/dev/null)
  # With the keys off this machine the hosting's link lives beside them, not
  # in the tree, so nothing shows the product is on Vercel (policy.py
  # detected_integrations) and every hosting step is skipped without a word.
  # A warning: a product on the vault for its database alone is valid.
  if ! product_uses vercel "$root"; then
    doctor_warn "sclaude sees no Vercel in this product (no .vercel, no vercel.json, not in its integrations): it offers no preview, production, listing or rollback" \
      "what to do: if it hosts on Vercel, add \"integrations\": [\"vercel\", …] — every one it uses — to .sclaude/team/policy.json and commit it"
  fi
  # Who the product's Vercel key is, through the seam, where asking is quick
  # (a workflow takes half a minute to start).
  if product_uses vercel "$root" \
     && [[ "$(python3 "$LIB/core/secret_ops.py" --way "$root" vercel-read 2>/dev/null)" != actions ]]; then
    if REPO="$root" secret_op vercel-read -- whoami >/dev/null 2>&1; then
      doctor_ok "vercel answers through the vault with the product's key"
    else
      doctor_warn "vercel does not answer through the vault — previews and production cannot ship" \
        "$SELF vault status"
    fi
  fi
}
