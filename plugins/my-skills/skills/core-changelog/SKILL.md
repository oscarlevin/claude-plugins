---
name: core-changelog
description: Move the PreTeXt CLI (the `pretext-cli` repo) to the latest PreTeXt core and PreFigure, and add changelog entries for the changes since the last CLI release. Use when preparing a CLI release, or when asked to "add core commits to the changelog" or "update the changelog from core".
---

# Add PreTeXt core changes to the CLI changelog

Before a CLI release, move the pins to the latest core and PreFigure. Then summarize the user-facing changes in PreTeXt core (the `pretext` repo) that the CLI release will pick up, and add them to the `[Unreleased]` section of `CHANGELOG.md`.

Work in the CLI checkout: the current repo if it has `scripts/fetch_core_commit.py`, otherwise usually `../pretext-cli`. Ask if neither is there. Every path and command below is relative to its root. Core's history is read from a core checkout, usually `../pretext`. If there is none, make a temporary one outside the CLI checkout with `git clone --bare --filter=blob:none https://github.com/PreTeXtBook/pretext.git`, which is enough for reading commit messages.

## 1. Move the pins

Always do this, without asking, and before reading any commits, since it sets the end of the range.

- **Core and Runestone Services:** run `uv run python scripts/fetch_core_commit.py`. It sets `CORE_COMMIT` to the latest commit on `PreTeXtBook/pretext` and `RUNESTONE_VERSION` to the latest release, then fetches both. The fetch replaces a linked `pretext/core/` with the pinned copy, so if core was linked, tell the user to link it again with `scripts/symlink_core.py`.
- **PreFigure:** find the latest release of `prefig` at `https://pypi.org/pypi/prefig/json` (`info.version`). In `pyproject.toml`, make it the lower bound in both the `prefigure` and `all` extras, for example `prefig[text]>=0.8.2,<0.9`, and raise the upper bound if the release is beyond it. Then run `uv lock --upgrade-package prefig` and `uv sync --all-extras`.

Run the full checks in `AGENTS.md` with the new pins. If a new version breaks something, tell the user, and do not go back to an older version without asking.

## 2. Find the commit range

- **Start:** the core commit given in the most recent release section of `CHANGELOG.md`, on the line `Includes updates to core through commit: [abc1234](…/commit/<full sha>)`. Use the full SHA from the link.
- **End:** the new `CORE_COMMIT` in `pretext/__init__.py`.
- In the core repo, run `git fetch -q https://github.com/PreTeXtBook/pretext.git master` so that both commits are available. Do not rely on `origin`, which may be a fork.

Do **not** add the `Includes updates to core through commit` line yourself. `scripts/update_changelog.py` writes it at release time from `CORE_COMMIT`.

## 3. Read the commit messages

Read only the commit messages, not the diffs:

```bash
cd ../pretext  # or wherever the core checkout is
git log --no-merges --format='%h %ad %s' --date=short <start>..<end>
git log --merges --format='%h %s' <start>..<end>
```

The merge commits (`Merge: <topic> (PR #NNNN)`) show how the individual commits group into features. Core commit messages begin with the area of the code they touch (`Assembly:`, `LaTeX:`, `EPUB:`, `Publisher variables:`, `Guide:`, …).

## 4. Decide what goes in

**Include** changes that authors or publishers would notice in their output or source:

- new elements, attributes, or publisher variables
- output fixes for any format (HTML, LaTeX/PDF, EPUB, XSL-FO, Beamer, reveal.js, Runestone, …)
- fixes to asset generation (PreFigure, Asymptote, latex-image, …)
- schema or name changes, especially ones that deprecate or rename something (put these under **Changed** and say what the replacement is)
- localization updates (one short line)

**Leave out:**

- Guide and documentation-only commits
- whitespace, indentation, or tab changes; `.git-blame-ignore-revs`
- rebuilt JavaScript/CSS dist files (`JS: update dist files`)
- changes that only touch the sample article, workbook, or other examples
- test-only and internal refactors that don't change output
- removal of unused internal strings

## 5. Write the entries

- Group entries under the `### Added`, `### Fixed`, and `### Changed` headings in `[Unreleased]`. Keep any entries already there (CLI changes) and add a heading only if it is missing.
- Write **one entry per feature**, not one per commit. A feature often spans many commits (publisher variable + assembly + each output format + schema).
- Write for PreTeXt authors: plain language, with element and attribute names in backticks. Say what changed for the user, not what code changed.
- If the PreFigure pin moved, add an entry under **Changed** with the new version and anything in it that authors would notice.
- Match the terse, one-sentence-per-item style of earlier releases in `CHANGELOG.md`.

## 6. Report back

Tell the user:

- the old and new versions of core, Runestone Services, and PreFigure, and the results of the checks
- the commit range you used
- a short summary of what you added under each heading
- what you left out, grouped by kind
- any judgment calls worth a second look, especially renames or deprecations that could break existing projects
