#!/usr/bin/env python3
"""Build a self-contained HTML walkthrough of a pull request or git range.

  walkthrough.py collect [TARGET]   fetch the diff; write diff.json and outline.txt
  walkthrough.py build DIR          combine diff.json and notes.json into HTML

Standard library only. Needs git, plus gh for pull requests.
"""

import argparse
import difflib
import hashlib
import html
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

sys.dont_write_bytecode = True  # keep the plugin folder clean
sys.path.insert(0, str(Path(__file__).resolve().parent))
from categories import CATEGORIES, classify  # noqa: E402

TEMPLATE = Path(__file__).resolve().parent.parent / "assets" / "template.html"
OUTLINE_LINES_PER_FILE = 600
QUIET_OUTLINE_LINES = 20
NOTE_WORDS = 60
PR_FIELDS = (
    "number,title,body,url,author,baseRefName,headRefName,headRefOid,"
    "additions,deletions,changedFiles,commits,closingIssuesReferences"
)
DIFF_FLAGS = [
    "--no-color", "--no-ext-diff", "--no-textconv", "-M",
    "--src-prefix=a/", "--dst-prefix=b/",
]


def fail(message):
    sys.exit(f"error: {message}")


def run(*cmd, check=True):
    """Return stdout as text, keeping carriage returns and odd bytes intact."""
    try:
        done = subprocess.run(cmd, capture_output=True)
    except FileNotFoundError:
        fail(f"`{cmd[0]}` is not installed")
    if done.returncode:
        if not check:
            return None
        fail(f"`{' '.join(cmd[:4])} ...` failed:\n{done.stderr.decode(errors='replace').strip()}")
    return done.stdout.decode("utf-8", errors="replace")


# ---------------------------------------------------------------- parsing

def unquote(path):
    """Undo git's C-style quoting of unusual file names."""
    if not (len(path) > 1 and path[0] == path[-1] == '"'):
        return path
    simple = {"n": 10, "t": 9, "r": 13, "a": 7, "b": 8, "f": 12, "v": 11}
    out = bytearray()
    for token in re.findall(r"\\[0-7]{3}|\\.|[^\\]+", path[1:-1]):
        if token[0] != "\\":
            out += token.encode()
        elif len(token) == 4:
            out.append(int(token[1:], 8) & 0xFF)
        else:
            out.append(simple.get(token[1], ord(token[1])))
    return out.decode("utf-8", errors="replace")


def side_path(text):
    path = unquote(text.rstrip("\t"))
    return None if path == "/dev/null" else path[2:]


def header_path(rest):
    """Path from `a/X b/X`; only needed when a file has no ---/+++ lines."""
    if rest.startswith('"'):
        return unquote(rest[: len(rest) // 2])[2:]
    return rest[: len(rest) // 2][2:]


def parse_diff(text):
    lines = text.split("\n")
    files, current, i = [], None, 0
    while i < len(lines):
        line = lines[i]
        i += 1
        if line.startswith("diff --git "):
            current = {
                "path": header_path(line[11:]), "old_path": None, "status": "modified",
                "binary": False, "mode": None, "hunks": [], "additions": 0, "deletions": 0,
            }
            files.append(current)
        elif current is None:
            continue
        elif line.startswith("new file mode"):
            current["status"] = "added"
        elif line.startswith("deleted file mode"):
            current["status"] = "deleted"
        elif line.startswith("old mode "):
            current["mode"] = line[9:]
        elif line.startswith("new mode "):
            current["mode"] = f"{current['mode']} → {line[9:]}"
        elif line.startswith(("rename from ", "copy from ")):
            current["status"] = "renamed" if line[0] == "r" else "copied"
            current["old_path"] = unquote(line.split(" from ", 1)[1])
        elif line.startswith(("rename to ", "copy to ")):
            current["path"] = unquote(line.split(" to ", 1)[1])
        elif line.startswith(("Binary files ", "GIT binary patch")):
            current["binary"] = True
        elif line.startswith("--- "):
            current["path"] = side_path(line[4:]) or current["path"]
        elif line.startswith("+++ "):
            current["path"] = side_path(line[4:]) or current["path"]
        elif match := re.match(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@ ?(.*)", line):
            old, new = int(match[1]), int(match[3])
            old_left = int(match[2] or 1)
            new_left = int(match[4] or 1)
            hunk = {"old": old, "new": new, "context": match[5], "lines": []}
            # Count lines instead of matching prefixes: a deleted SQL comment
            # reads "--- like this" and must not be taken for a file header.
            while i < len(lines) and (old_left > 0 or new_left > 0):
                kind, body = lines[i][:1], lines[i][1:]
                i += 1
                if kind == "\\":
                    hunk["lines"].append(["\\", body.strip()])
                    continue
                if kind == "-":
                    old_left -= 1
                    current["deletions"] += 1
                elif kind == "+":
                    new_left -= 1
                    current["additions"] += 1
                else:
                    kind = " "
                    old_left -= 1
                    new_left -= 1
                hunk["lines"].append([kind, body])
            if i < len(lines) and lines[i].startswith("\\"):
                hunk["lines"].append(["\\", lines[i][1:].strip()])
                i += 1
            if old_left or new_left:
                fail(f"the diff for {current['path']} ends early; fetch it again")
            current["hunks"].append(hunk)
    return files


# ---------------------------------------------------------------- collect

def default_base():
    head = run("git", "symbolic-ref", "--short", "refs/remotes/origin/HEAD", check=False)
    if head:
        return head.strip()
    for name in ("origin/main", "origin/master", "main", "master"):
        if run("git", "rev-parse", "--verify", "--quiet", name, check=False):
            return name
    fail("cannot tell which branch to compare with; pass --base")


def collect_pr(target, repo):
    where = ["-R", repo] if repo else []
    pr = json.loads(run("gh", "pr", "view", target, *where, "--json", PR_FIELDS))
    diff = run("gh", "pr", "diff", target, *where)
    owner_repo = "/".join(pr["url"].split("/")[3:5])
    meta = {
        "title": pr["title"], "label": f"{owner_repo} #{pr['number']}", "url": pr["url"],
        "author": (pr["author"] or {}).get("login", ""), "base": pr["baseRefName"],
        "head": pr["headRefName"], "head_oid": pr["headRefOid"], "body": pr["body"] or "",
        "commits": [c["messageHeadline"] for c in pr["commits"]],
        "issues": [i["url"] for i in pr["closingIssuesReferences"]],
        "expected": [pr["changedFiles"], pr["additions"], pr["deletions"]],
        "slug": f"{owner_repo.replace('/', '-')}-pr-{pr['number']}",
    }
    return meta, diff


def collect_local(target, base):
    if target and ".." in target:
        spec = target
        old, new = re.split(r"\.{2,3}", target, maxsplit=1)
        old, new = old or "HEAD", new or "HEAD"
    else:
        old, new = base or default_base(), target or "HEAD"
        spec = f"{old}...{new}"
    # Resolve both ends first, so a typo gives a clear error.
    for ref in (old, new):
        if not run("git", "rev-parse", "--verify", "--quiet", "--end-of-options",
                   f"{ref}^{{commit}}", check=False):
            fail(f"no commit or branch called {ref!r} here (is this the right repo?)")
    diff = run("git", "diff", *DIFF_FLAGS, "--end-of-options", spec, "--")
    stat = run("git", "diff", *DIFF_FLAGS, "--numstat", "--end-of-options", spec, "--")
    rows = [row.split("\t") for row in stat.splitlines() if row.count("\t") >= 2]
    counts = [[int(n) if n.isdigit() else 0 for n in row[:2]] for row in rows]
    name = new
    if new == "HEAD":
        name = run("git", "rev-parse", "--abbrev-ref", "HEAD").strip()
    repo = Path(run("git", "rev-parse", "--show-toplevel").strip()).name
    log = run("git", "log", "--format=%s", "--end-of-options", f"{old}..{new}", "--")
    meta = {
        "title": f"{old} → {name}", "label": repo, "url": "", "base": old, "head": name,
        "author": "", "head_oid": run("git", "rev-parse", f"{new}^{{commit}}").strip(),
        "body": "", "commits": log.splitlines(), "issues": [],
        "expected": [len(rows), sum(c[0] for c in counts), sum(c[1] for c in counts)],
        "slug": re.sub(r"[^\w.-]+", "-", f"{repo}-{name}"),
    }
    if new == "HEAD" and run("git", "status", "--porcelain"):
        print("warning: uncommitted changes are not part of this walkthrough", file=sys.stderr)
    return meta, diff


def write_outline(meta, files, path):
    """The version Claude reads: numbered hunks, long files cut short."""
    out = [
        f"# {meta['label']}: {meta['title']}", f"head commit: {meta['head_oid']}",
        f"base: {meta['base']}", f"issues: {', '.join(meta['issues']) or 'none linked'}",
        "commits:", *(f"  - {c}" for c in meta["commits"]),
        "", "## Description", meta["body"].strip() or "(none)", "",
    ]
    for item in files:
        quiet = CATEGORIES[item["category"]][1]
        out.append(
            f"\n===== FILE {json.dumps(item['path'], ensure_ascii=False)} [{item['category']}] "
            f"{item['status']} +{item['additions']} -{item['deletions']}"
            + (f" (was {item['old_path']})" if item["old_path"] else "")
            + (" binary" if item["binary"] else "")
        )
        rows = []
        for number, hunk in enumerate(item["hunks"], 1):
            rows.append(f"--- hunk {number}: old {hunk['old']}, new {hunk['new']} {hunk['context']}")
            rows += [kind + text.rstrip("\r") for kind, text in hunk["lines"]]
        limit = QUIET_OUTLINE_LINES if quiet else OUTLINE_LINES_PER_FILE
        out += rows[:limit]
        if len(rows) > limit:
            out.append(
                f"[cut: {len(rows) - limit} more lines; the page still shows them all, "
                "and diff.json has them]"
            )
    path.write_text("\n".join(out) + "\n", encoding="utf-8")


def collect(args):
    target = args.target
    if target and (re.fullmatch(r"#?\d+", target) or re.match(r"https://", target)):
        meta, diff = collect_pr(target.lstrip("#"), args.repo)
    else:
        if args.repo:
            fail("--repo only applies to a pull request number")
        meta, diff = collect_local(target, args.base)

    files = parse_diff(diff)
    if not files:
        fail("there are no changes to walk through")
    for item in files:
        item["category"] = classify(item["path"])
        if item["category"] not in CATEGORIES:
            fail(f"categories.py returned {item['category']!r}, which is not in CATEGORIES")
    found = [len(files), sum(f["additions"] for f in files), sum(f["deletions"] for f in files)]
    if found != meta["expected"]:
        fail(f"incomplete diff: parsed files/added/deleted {found}, expected {meta['expected']}")

    folder = Path(args.out or Path.home() / "pr-walkthroughs" / meta["slug"]).expanduser()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "diff.json").write_text(json.dumps({"meta": meta, "files": files}), encoding="utf-8")
    write_outline(meta, files, folder / "outline.txt")
    print(f"{found[0]} files, +{found[1]} -{found[2]}, totals verified")
    for key, (heading, quiet) in CATEGORIES.items():
        group = [f["path"] for f in files if f["category"] == key]
        if group:
            print(f"  {heading}{' (notes optional)' if quiet else ''}: {', '.join(group)}")
    print(f"read:  {folder / 'outline.txt'}\nwrite: {folder / 'notes.json'}")
    if (folder / "notes.json").exists():
        print("note:  notes.json is left from an earlier run; check it against this diff")


# ---------------------------------------------------------------- build

def inline(text):
    """Escape, then allow `code`."""
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", html.escape(text))


def prose(text):
    """Inline formatting plus blank-line paragraphs."""
    return "".join(f"<p>{inline(p.strip())}</p>" for p in re.split(r"\n\s*\n", text) if p.strip())


def short_name(path, names):
    """File name for the sidebar, with its folder when the name alone is vague."""
    parts = path.split("/")
    vague = names.count(parts[-1]) > 1 or parts[-1].startswith(("__init__.", "index."))
    return "/".join(parts[-2:] if vague else parts[-1:])


def mark_words(old, new):
    """Highlight the words that differ, unless the lines have little in common."""
    a, b = (re.findall(r"\w+|\s+|[^\w\s]", s) for s in (old, new))
    if len(a) + len(b) > 400:
        return html.escape(old), html.escape(new)
    matcher = difflib.SequenceMatcher(None, a, b, autojunk=False)
    if matcher.ratio() < 0.5:
        return html.escape(old), html.escape(new)
    left, right = [], []
    for op, a1, a2, b1, b2 in matcher.get_opcodes():
        for out, words in ((left, a[a1:a2]), (right, b[b1:b2])):
            piece = html.escape("".join(words))
            out.append(piece if op == "equal" or not piece else f"<mark>{piece}</mark>")
    return "".join(left), "".join(right)


def render_hunk(hunk, show_cr):
    raw = [
        [kind, text[:-1] + ("␍" if show_cr else "") if text.endswith("\r") else text]
        for kind, text in hunk["lines"]
    ]
    shown = [html.escape(text) for _, text in raw]
    # Pair up "N removed, then N added" runs for word-level highlighting.
    kinds = "".join(kind for kind, _ in raw)
    for match in re.finditer(r"(-+)(\++)", kinds):
        if len(match[1]) == len(match[2]):
            for old_i, new_i in zip(range(*match.span(1)), range(*match.span(2))):
                shown[old_i], shown[new_i] = mark_words(raw[old_i][1], raw[new_i][1])
    rows, old, new = [], hunk["old"], hunk["new"]
    names = {"+": "add", "-": "del", " ": "ctx", "\\": "meta"}
    for (kind, _), text in zip(raw, shown):
        left = old if kind in "- " else ""
        right = new if kind in "+ " else ""
        old += kind in "- "
        new += kind in "+ "
        sign = kind if kind in "+-" else ""
        rows.append(
            f'<tr class="{names[kind]}"><td class="n">{left}</td><td class="n">{right}</td>'
            f'<td class="s">{sign}</td><td class="c">{text}</td></tr>'
        )
    return f'<div class="scroll"><table class="diff">{"".join(rows)}</table></div>'


def render_file(item, note, anchor, pr_url):
    path = html.escape(item["path"])
    quiet = CATEGORIES[item["category"]][1]
    head = [f'<span class="path">{path}</span>']
    if item["status"] != "modified":
        head.append(f'<span class="tag">{item["status"]}</span>')
    head.append(f'<span class="plus">+{item["additions"]}</span> <span class="minus">−{item["deletions"]}</span>')

    body = []
    if note:
        body.append(
            f'<dl class="note"><dt>What</dt><dd>{prose(note["what"])}</dd>'
            f'<dt>Why</dt><dd>{prose(note["why"])}</dd></dl>'
        )
    else:
        body.append('<p class="fine">No explanation was written for this file.</p>')
    if item["old_path"]:
        body.append(f'<p class="fine">Previously <code>{html.escape(item["old_path"])}</code></p>')
    if item["mode"]:
        body.append(f'<p class="fine">File mode {html.escape(item["mode"])}</p>')
    if item["binary"]:
        body.append('<p class="fine">Binary file; no text diff to show.</p>')
    elif not item["hunks"]:
        body.append('<p class="fine">No lines changed.</p>')
    endings = {
        text.endswith("\r") for h in item["hunks"] for kind, text in h["lines"] if kind != "\\"
    }
    hunk_notes = (note or {}).get("hunks", {})
    for number, hunk in enumerate(item["hunks"], 1):
        context = html.escape(hunk["context"].rstrip("\r"))
        body.append(f'<div class="hunk"><p class="where">Line {hunk["new"]} <code>{context}</code></p>'
                    if context else f'<div class="hunk"><p class="where">Line {hunk["new"]}</p>')
        if str(number) in hunk_notes:
            body.append(f'<div class="hunk-note">{prose(hunk_notes[str(number)])}</div>')
        body.append(render_hunk(hunk, len(endings) == 2) + "</div>")
    if pr_url:
        digest = hashlib.sha256(item["path"].encode()).hexdigest()
        link = html.escape(f"{pr_url}/files#diff-{digest}", quote=True)
        body.append(f'<p class="fine"><a href="{link}">View this file on GitHub</a></p>')
    return (
        f'<details class="file" id="{anchor}"{"" if quiet else " open"}><summary>{" ".join(head)}'
        f'</summary><div class="body">{"".join(body)}</div></details>'
    )


def check_notes(notes, files):
    """Return (errors, warnings). Errors stop the build."""
    errors, warnings = [], []
    if not isinstance(notes, dict) or not isinstance(notes.get("files"), dict):
        return ["notes.json needs a `files` object"], []

    def text(value, where):
        if not isinstance(value, str) or not value.strip():
            errors.append(f"{where} is missing or empty")
        elif len(value.split()) > NOTE_WORDS:
            warnings.append(f"{where} is {len(value.split())} words; aim for under {NOTE_WORDS}")

    text(notes.get("summary"), "summary")
    sections = notes.get("sections", {})
    for key in sections:
        if key not in {f["category"] for f in files}:
            errors.append(f"sections.{key} matches no section in this diff")
        else:
            text(sections[key], f"sections.{key}")
    by_path = {f["path"]: f for f in files}
    for path, note in notes["files"].items():
        if path not in by_path:
            errors.append(f"{path} is not in the diff")
            continue
        if not isinstance(note, dict):
            errors.append(f"{path} needs an object with `what` and `why`")
            continue
        text(note.get("what"), f"{path}: what")
        text(note.get("why"), f"{path}: why")
        for number, value in note.get("hunks", {}).items():
            if number not in {str(n) for n in range(1, len(by_path[path]["hunks"]) + 1)}:
                errors.append(f"{path}: there is no hunk {number}")
            else:
                text(value, f"{path}: hunk {number}")
    for item in files:
        if item["path"] not in notes["files"] and not CATEGORIES[item["category"]][1]:
            errors.append(f"{item['path']} has no note")
    return errors, warnings


def build(args):
    folder = Path(args.folder).expanduser()
    try:
        data = json.loads((folder / "diff.json").read_text(encoding="utf-8"))
        notes = json.loads((folder / "notes.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as problem:
        fail(str(problem))
    meta, files = data["meta"], data["files"]
    errors, warnings = check_notes(notes, files)
    for warning in warnings:
        print(f"warning: {warning}", file=sys.stderr)
    if errors:
        fail("fix notes.json:\n  - " + "\n  - ".join(errors))

    order = {path: n for n, path in enumerate(notes["files"])}
    names = [f["path"].rsplit("/", 1)[-1] for f in files]
    nav, main = [], []
    for key, (heading, _) in CATEGORIES.items():
        group = sorted(
            (f for f in files if f["category"] == key),
            key=lambda f: order.get(f["path"], len(order)),
        )
        if not group:
            continue
        count = f'{len(group)} file{"s" if len(group) != 1 else ""}'
        nav.append(f'<h2><a href="#{key}">{html.escape(heading)}</a></h2><ul>')
        main.append(f'<section id="{key}"><h2>{html.escape(heading)} <small>{count}</small></h2>')
        if key in notes.get("sections", {}):
            main.append(f'<div class="intro">{prose(notes["sections"][key])}</div>')
        for item in group:
            anchor = "f-" + hashlib.sha256(item["path"].encode()).hexdigest()[:12]
            path = html.escape(item["path"], quote=True)
            name = html.escape(short_name(item["path"], names))
            nav.append(
                f'<li><input type="checkbox" data-file="{anchor}" aria-label="Reviewed {path}">'
                f'<a href="#{anchor}" title="{path}">{name}</a></li>'
            )
            main.append(render_file(item, notes["files"].get(item["path"]), anchor, meta["url"]))
        nav.append("</ul>")
        main.append("</section>")

    label = html.escape(meta["label"])
    if meta["url"]:
        label = f'<a href="{html.escape(meta["url"], quote=True)}">{label}</a>'
    author = f' by {html.escape(meta["author"])}' if meta["author"] else ""
    values = {
        "TITLE": html.escape(f"{meta['label']}: {meta['title']}"),
        "HEADING": inline(meta["title"]),
        "BYLINE": f"{label}{author}, <code>{html.escape(meta['head'])}</code> into "
                  f"<code>{html.escape(meta['base'])}</code> at <code>{meta['head_oid'][:7]}</code>",
        "TOTALS": f'{meta["expected"][0]} files <span class="plus">+{meta["expected"][1]}</span> '
                  f'<span class="minus">−{meta["expected"][2]}</span>',
        "SUMMARY": prose(notes["summary"]),
        "NAV": "".join(nav),
        "MAIN": "".join(main),
        "STORE": html.escape(f"{meta['slug']}@{meta['head_oid']}", quote=True),
        "DATE": date.today().isoformat(),
    }
    # One pass, so a diff containing "{{NAV}}" is never expanded.
    page = re.sub(r"\{\{([A-Z]+)\}\}", lambda m: values[m[1]], TEMPLATE.read_text(encoding="utf-8"))
    output = folder / "walkthrough.html"
    output.write_text(page, encoding="utf-8")
    print(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("collect", help="fetch and parse a diff")
    one.add_argument("target", nargs="?", help="PR number or URL, branch, or A..B range (default: current branch)")
    one.add_argument("--repo", help="owner/name, for a PR number outside the current repo")
    one.add_argument("--base", help="branch to compare with (default: the remote's default branch)")
    one.add_argument("--out", help="output folder (default: ~/pr-walkthroughs/<name>)")
    one.set_defaults(run=collect)
    two = commands.add_parser("build", help="write walkthrough.html")
    two.add_argument("folder")
    two.set_defaults(run=build)
    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
