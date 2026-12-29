"""Grouping rules for pr-walkthrough: which section each changed file goes in.

CATEGORIES sets the section order on the page. A "quiet" category starts
collapsed, and its files may go without a note (lockfiles, generated output).
"""

from pathlib import PurePosixPath

# key: (heading, quiet?)
CATEGORIES = {
    "code": ("Code", False),
    "tests": ("Tests", False),
    "docs": ("Documentation", False),
    "config": ("Config & CI", False),
    "other": ("Other", False),
    "generated": ("Generated & lockfiles", True),
}

LOCKFILES = {
    "uv.lock", "poetry.lock", "Pipfile.lock", "package-lock.json", "yarn.lock",
    "pnpm-lock.yaml", "Cargo.lock", "Gemfile.lock", "composer.lock", "go.sum",
}
CODE_EXT = {
    ".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".vue", ".svelte", ".rb",
    ".go", ".rs", ".java", ".kt", ".c", ".h", ".cc", ".cpp", ".hpp", ".cs", ".swift",
    ".php", ".sh", ".bash", ".sql", ".r", ".jl", ".lua", ".css", ".scss", ".less",
    ".html", ".xsl", ".xslt", ".sage",
}
DOC_EXT = {".md", ".rst", ".txt", ".adoc"}
CONFIG_NAMES = {"Dockerfile", "Makefile", "requirements.txt", ".gitignore", ".gitattributes"}
CONFIG_EXT = {".json", ".yml", ".yaml", ".toml", ".ini", ".cfg", ".lock"}


def personal_rules(path: PurePosixPath) -> "str | None":
    """Your calls on the ambiguous files. Return a CATEGORIES key, or None.

    Runs before every rule below, so whatever you return here wins.
    """
    # TODO(oscar): decide where the ambiguous files go. See SKILL.md, "Grouping".
    return None


def classify(path_str: str) -> str:
    path = PurePosixPath(path_str)
    choice = personal_rules(path)
    if choice is not None:
        return choice

    name, ext = path.name, path.suffix.lower()
    folders = {part.lower() for part in path.parts[:-1]}

    if name in LOCKFILES or name.endswith((".min.js", ".min.css", ".map", ".snap")):
        return "generated"
    if (
        folders & {"test", "tests", "__tests__", "spec", "e2e"}
        or name.startswith("test_")
        or name == "conftest.py"
        or path.stem.endswith(("_test", ".test", ".spec", "_spec"))
    ):
        return "tests"
    if ".github" in folders or name in CONFIG_NAMES:
        return "config"
    if ext in DOC_EXT or name in {"LICENSE", "README", "CHANGELOG"}:
        return "docs"
    if ext in CONFIG_EXT:
        return "config"
    if ext in CODE_EXT:
        return "code"
    return "other"
