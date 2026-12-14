"""
Downloadable lab projects: turn a certification domain's sample implementations into a small, runnable
project (README with per-OS setup and run steps, run scripts, source files) and package it as a zip.

The AI writes the files; this module parses its reply, keeps only safe relative paths within size limits,
adds the architecture and exercises from the lab as docs, and builds the zip.
"""
import io
import json
import posixpath
import re
import zipfile
from datetime import datetime
from typing import Optional

MAX_FILES = 40
MAX_FILE_CHARS = 200_000
MAX_TOTAL_CHARS = 1_500_000
DOCS = ("docs/ARCHITECTURE.md", "docs/EXERCISES.md")

_FILE_RE = re.compile(r"^<<<FILE[ \t]+(.+?)[ \t]*>>>[ \t]*\r?\n(.*?)\r?\n?<<<END FILE>>>", re.S | re.M)
_SAFE_SEGMENT_RE = re.compile(r"^[A-Za-z0-9._\- ]+$")
_CRLF_EXTENSIONS = (".ps1", ".bat", ".cmd")

# File references in the README and scripts that must exist in the project
_REF_RE = re.compile(
    r"(?<![\w/:.\-\\$<{])((?:\.[/\\])?[\w.\-]+(?:[/\\][\w.\-]+)*\."
    r"(?:sh|ps1|py|ya?ml|tf|tfvars|js|mjs|ts|sql|txt|toml|go|java|cs|json))(?![\w/\\])"
)
_RUNTIME_NAMES = {"package-lock.json", "terraform.tfstate", "terraform.tfstate.backup", "go.sum"}
# Folders the scripts create at runtime (virtual environments, dependencies, build output)
_RUNTIME_DIRS = {".venv", "venv", "env", "node_modules", "__pycache__", ".terraform", "dist", "build", "target", "bin", "obj"}
_TEXT_FIXES = {"$\\rightarrow$": "→", "$\\to$": "→", "$\\leftarrow$": "←", "$\\times$": "×"}


class ProjectError(ValueError):
    """The AI reply could not be turned into a usable project (callers retry, then report a clean error)."""


def slugify(value: str, fallback: str = "lab-project") -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (value or "").lower()).strip("-")[:60].strip("-")
    return slug or fallback


def safe_path(raw: str) -> Optional[str]:
    """A normalised relative path inside the project, or None if it could escape or is unusual."""
    path = (raw or "").strip().strip("`'\"").replace("\\", "/")
    while path.startswith("./"):
        path = path[2:]
    if not path or len(path) > 200 or path.startswith("/") or ":" in path:
        return None
    parts = path.split("/")
    if any(p in ("", ".", "..") or not _SAFE_SEGMENT_RE.match(p) or p.strip() != p for p in parts):
        return None
    return posixpath.join(*parts)


def missing_references(files: list[dict]) -> list[str]:
    """Files the README or run scripts tell the learner to use that are not in the project.
    './x' and '.\\x' in the README must match from the project root (that is where it says to open the terminal);
    other mentions may be relative to a sub-folder."""
    paths = {f["path"] for f in files}
    problems = []
    for f in files:
        name = f["path"].lower()
        if not (name == "readme.md" or name.endswith((".sh", ".ps1")) or name in ("makefile", "justfile")):
            continue
        base = posixpath.dirname(f["path"])
        for raw in sorted(set(_REF_RE.findall(f["content"]))):
            ref = raw.replace("\\", "/")
            rooted = ref.startswith("./")
            ref = ref[2:] if rooted else ref
            if (ref in _RUNTIME_NAMES or posixpath.basename(ref) in _RUNTIME_NAMES
                    or _RUNTIME_DIRS & set(ref.split("/")[:-1])):
                continue
            candidates = {ref, posixpath.normpath(posixpath.join(base, ref))}
            if candidates & paths:
                continue
            if not (rooted and name == "readme.md") and any(p.endswith("/" + ref) for p in paths):
                continue
            problems.append(f"{f['path']} refers to {raw}, which is not in the project")
    return problems[:15]


def parse_files(text: str, limit: int = MAX_FILES) -> list[dict]:
    """<<<FILE path>>> … <<<END FILE>>> blocks with safe paths, within the size limits (generated docs excluded)."""
    files, seen, total = [], set(), 0
    for raw_path, content in _FILE_RE.findall(text):
        path = safe_path(raw_path)
        if not path or path.lower() in seen or path in DOCS:
            continue
        if not content.strip() or len(content) > MAX_FILE_CHARS or total + len(content) > MAX_TOTAL_CHARS:
            continue
        seen.add(path.lower())
        total += len(content)
        if path.lower().endswith(".md"):
            for bad, good in _TEXT_FIXES.items():
                content = content.replace(bad, good)
        files.append({"path": path, "content": content.rstrip() + "\n"})
        if len(files) >= limit:
            break
    return files


def merge_files(project: dict, updates: list[dict]) -> dict:
    """A copy of the project with updated files replaced and new ones added (README stays first)."""
    by_path = {f["path"]: f for f in project["files"]}
    for f in updates:
        if f["path"] in by_path or len(by_path) < MAX_FILES:
            by_path[f["path"]] = f
    merged = sorted(by_path.values(), key=lambda f: (f["path"].lower() != "readme.md", f["path"].count("/"), f["path"].lower()))
    out = {**project, "files": merged}
    out["problems"] = missing_references(merged)
    return out


def format_files(project: dict) -> str:
    return "\n".join(f"<<<FILE {f['path']}>>>\n{f['content'].rstrip()}\n<<<END FILE>>>" for f in project["files"])


def parse_project_response(text: str) -> dict:
    """Reply layout: a ```json manifest, then files as <<<FILE path>>> … <<<END FILE>>> blocks.
    Returns {"name", "title", "summary", "files": [{"path", "content"}]}."""
    from app.services.ai_service import _parse_json   # shared tolerant JSON parser

    first = text.find("<<<FILE")
    if first < 0:
        raise ProjectError("reply contained no files")
    try:
        manifest = _parse_json(text[:first])
    except ValueError:
        manifest = {}

    files = parse_files(text)
    readme = next((f for f in files if f["path"].lower() == "readme.md"), None)
    if readme is None or len(readme["content"]) < 300:
        raise ProjectError("project has no usable README.md")
    if len(files) < 2:
        raise ProjectError("project has no source files")
    files.sort(key=lambda f: (f["path"].lower() != "readme.md", f["path"].count("/"), f["path"].lower()))

    title = str(manifest.get("title") or "").strip()[:200]
    return {
        "name": slugify(str(manifest.get("name") or title)),
        "title": title or "Lab project",
        "summary": str(manifest.get("summary") or "").strip()[:1000],
        "files": files,
        "problems": missing_references(files),
    }


def _architecture_doc(lab: dict, unit_title: str) -> str:
    arch = lab.get("architecture") or {}
    out = [f"# Reference architecture — {arch.get('title') or unit_title}", ""]
    if arch.get("description"):
        out += [arch["description"], ""]
    if arch.get("mermaid"):
        out += ["The diagram renders on GitHub, in VS Code (with a Mermaid extension) or at https://mermaid.live.", "",
                "```mermaid", arch["mermaid"], "```", ""]
    if arch.get("components"):
        out += ["## Components", ""] + [f"- **{c['name']}** — {c.get('role', '')}" for c in arch["components"]] + [""]
    return "\n".join(out)


def _exercises_doc(lab: dict, unit_title: str) -> str:
    out = [f"# Exercises — {unit_title}", "",
           "Work through these after you have the project running (see README.md).", ""]
    for i, item in enumerate(lab.get("labs") or [], 1):
        out += [f"## Lab {i}: {item['title']}", ""]
        if item.get("goal"):
            out += [f"**Goal:** {item['goal']}", ""]
        out += [f"{n}. {step}" for n, step in enumerate(item.get("steps") or [], 1)] + [""]
        if item.get("verify"):
            out += [f"**Check:** {item['verify']}", ""]
    if lab.get("exam_tips"):
        out += ["## Exam tips", ""] + [f"- {t}" for t in lab["exam_tips"]] + [""]
    return "\n".join(out)


_README_NOTE = ("\n---\n\n*This practice project was generated by AI from your study material. Read the scripts "
                "before running them, use a sandbox or free-tier account for anything that touches the cloud, and run "
                "the clean-up script when you are done. If a step fails, see Troubleshooting above — fixing it is "
                "good practice too.*\n")


def add_docs(project: dict, lab: dict, unit_title: str) -> dict:
    """Append the lab's architecture and exercises (no AI needed) under docs/, and a note to the README."""
    for f in project["files"]:
        if f["path"].lower() == "readme.md" and _README_NOTE.strip() not in f["content"]:
            f["content"] = f["content"].rstrip() + "\n" + _README_NOTE
    docs = []
    if lab.get("architecture"):
        docs.append({"path": DOCS[0], "content": _architecture_doc(lab, unit_title)})
    if lab.get("labs") or lab.get("exam_tips"):
        docs.append({"path": DOCS[1], "content": _exercises_doc(lab, unit_title)})
    project["files"] = [f for f in project["files"] if f["path"] not in DOCS] + docs
    return project


def build_zip(project: dict) -> bytes:
    """Zip with one top-level folder; Windows scripts get CRLF, shell scripts LF and the executable bit."""
    root = project.get("name") or "lab-project"
    buf = io.BytesIO()
    now = datetime.utcnow().timetuple()[:6]
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in project["files"]:
            content = f["content"].replace("\r\n", "\n")
            if f["path"].lower().endswith(_CRLF_EXTENSIONS):
                content = content.replace("\n", "\r\n")
            info = zipfile.ZipInfo(f"{root}/{f['path']}", date_time=now)
            info.compress_type = zipfile.ZIP_DEFLATED
            mode = 0o755 if f["path"].endswith(".sh") else 0o644
            info.external_attr = (0o100000 | mode) << 16
            zf.writestr(info, content.encode("utf-8"))
    return buf.getvalue()


def summary(project_json: Optional[str]) -> Optional[dict]:
    """What the UI needs (no file contents)."""
    if not project_json:
        return None
    p = json.loads(project_json)
    return {"name": p["name"], "title": p["title"], "summary": p.get("summary", ""),
            "files": [{"path": f["path"], "size": len(f["content"].encode("utf-8"))} for f in p["files"]]}
