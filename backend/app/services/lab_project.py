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

MAX_FILES = 50
MAX_FILE_CHARS = 200_000
MAX_TOTAL_CHARS = 1_500_000
DOCS = ("docs/ARCHITECTURE.md", "docs/EXERCISES.md")
CLOUD_README = "README.cloud.md"     # cloud sections from the AWS/GCP step, merged into README.md by the server
TARGETS = ("aws", "gcp")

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


def script_problems(files: list[dict]) -> list[str]:
    """The bash and PowerShell runners must offer the same targets."""
    by_path = {f["path"]: f["content"].lower() for f in files}
    problems = []
    for name in ("run", "cleanup"):
        sh, ps1 = by_path.get(f"{name}.sh"), by_path.get(f"{name}.ps1")
        if sh is None and ps1 is None:
            continue
        if sh is None or ps1 is None:
            problems.append(f"{name}.sh and {name}.ps1 must both exist in the project root")
            continue
        for target in TARGETS:
            if re.search(rf"\b{target}\b", sh) and not re.search(rf"\b{target}\b", ps1):
                problems.append(f"{name}.ps1 does not handle the {target} target that {name}.sh handles")
            elif re.search(rf"\b{target}\b", ps1) and not re.search(rf"\b{target}\b", sh):
                problems.append(f"{name}.sh does not handle the {target} target that {name}.ps1 handles")
    return problems


def project_problems(files: list[dict]) -> list[str]:
    return missing_references(files) + script_problems(files)


def _sections(markdown: str) -> tuple[str, list[tuple[str, str]]]:
    """(text before the first '## ' heading, [(heading, section text including the heading)])."""
    parts = re.split(r"(?m)^(?=## )", markdown)
    head = parts[0] if parts and not parts[0].startswith("## ") else ""
    sections = []
    for part in parts[1 if head or (parts and not parts[0].startswith("## ")) else 0:]:
        if part.startswith("## "):
            sections.append((part.splitlines()[0][3:].strip(), part.rstrip() + "\n"))
    return head, sections


def _anchor(heading: str) -> str:
    return re.sub(r"[^\w\- ]", "", heading.lower()).strip().replace(" ", "-")


def compose_readme(local: str, cloud: str) -> str:
    """README = title/intro, contents, 'Choose where to run', the local sections, then the cloud sections."""
    head, local_sections = _sections(local)
    _, cloud_sections = _sections(cloud)
    choose = [s for s in cloud_sections if "choose" in s[0].lower()]
    rest = [s for s in cloud_sections if s not in choose]
    ordered = choose + local_sections + rest
    contents = "## Contents\n\n" + "\n".join(f"- [{h}](#{_anchor(h)})" for h, _ in ordered) + "\n"
    return "\n".join([head.rstrip() + "\n", contents] + [text for _, text in ordered])


def readme_shrank(old: str, new: str) -> bool:
    """True if a rewritten README lost a section or a large part of its text."""
    old_headings = {h.lower() for h, _ in _sections(old)[1]}
    new_headings = {h.lower() for h, _ in _sections(new)[1]}
    return bool(old_headings - new_headings) or len(new) < 0.85 * len(old)


def merge_files(project: dict, updates: list[dict]) -> dict:
    """A copy of the project with updated files replaced and new ones added (README stays first)."""
    by_path = {f["path"]: f for f in project["files"]}
    for f in updates:
        if f["path"] in by_path or len(by_path) < MAX_FILES:
            by_path[f["path"]] = f
    merged = sorted(by_path.values(), key=lambda f: (f["path"].lower() != "readme.md", f["path"].count("/"), f["path"].lower()))
    out = {**project, "files": merged}
    out["problems"] = project_problems(merged)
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
        "problems": project_problems(files),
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


# ─── Dependency check against the package registries ─────────────────────────
# Models invent package names and pin versions that have no wheels for current runtimes. Every Python and
# Node dependency is looked up: unknown packages are reported (the review fixes them) and known ones are
# pinned to the current release, which is published and installable today.

_REQ_RE = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._\-]*)(\[[^\]]*\])?\s*(?:(==|>=|~=|<=|>|<|!=)\s*([^\s;#,]+))?(.*)$")
_REGISTRY_TIMEOUT = 10


_RELEASE_RE = re.compile(r"^\d+(?:\.\d+)*$")


def _release_key(v: str) -> tuple:
    return tuple(int(x) for x in v.split("."))


def _major_of(spec: Optional[str]) -> Optional[int]:
    m = re.search(r"\d+", spec or "")
    return int(m.group()) if m else None


def _pick(info: tuple[str, list[str]], wanted: Optional[str]) -> Optional[str]:
    """Newest final release in the same major version as the requested one (newest overall if none was
    requested or that major has no release); avoids breaking API changes from a major upgrade."""
    latest, versions = info
    releases = sorted((v for v in versions if _RELEASE_RE.match(v)), key=_release_key)
    major = _major_of(wanted)
    same = [v for v in releases if major is not None and _release_key(v)[0] == major]
    return (same or releases or [latest])[-1]


async def _latest_versions(kind: str, names: set[str]) -> dict:
    """name -> (latest version, [all versions]), or None if the registry says it does not exist. Names that
    could not be checked (network errors) are left out."""
    import asyncio
    import httpx

    async def one(client, name):
        url = f"https://pypi.org/pypi/{name}/json" if kind == "pypi" else f"https://registry.npmjs.org/{name}"
        try:
            r = await client.get(url)
        except httpx.HTTPError:
            return name, ...
        if r.status_code == 404:
            return name, None
        if r.is_error:
            return name, ...
        data = r.json()
        if kind == "pypi":
            return name, (data.get("info", {}).get("version"), list(data.get("releases", {})))
        return name, (data.get("dist-tags", {}).get("latest"), list(data.get("versions", {})))

    async with httpx.AsyncClient(timeout=_REGISTRY_TIMEOUT, follow_redirects=True,
                                 headers={"User-Agent": "lab-project-builder"}) as client:
        results = await asyncio.gather(*(one(client, n) for n in sorted(names)))
    return {n: v for n, v in results if v is not ...}


def _requirement_names(content: str) -> list[tuple[int, re.Match]]:
    out = []
    for i, line in enumerate(content.splitlines()):
        s = line.strip()
        if not s or s.startswith(("#", "-", "git+", "http:", "https:", "./", "../")):
            continue
        m = _REQ_RE.match(s)
        if m:
            out.append((i, m))
    return out


async def check_dependencies(project: dict, pin: bool) -> list[str]:
    """Report dependencies that do not exist; with pin=True, also pin the rest to their current release
    (in place). Network failures are ignored: the project is still usable."""
    problems = []
    for f in project["files"]:
        name = posixpath.basename(f["path"]).lower()
        try:
            if name == "requirements.txt" or (name.startswith("requirements") and name.endswith(".txt")):
                entries = _requirement_names(f["content"])
                latest = await _latest_versions("pypi", {m.group(1).lower() for _, m in entries})
                lines = f["content"].splitlines()
                for i, m in entries:
                    pkg = m.group(1).lower()
                    if pkg in latest and latest[pkg] is None:
                        problems.append(f"{f['path']}: package '{m.group(1)}' does not exist on PyPI — use the real package name")
                    elif pin and latest.get(pkg):
                        version = _pick(latest[pkg], m.group(4))
                        lines[i] = f"{m.group(1)}{m.group(2) or ''}=={version}" + (m.group(5) or "").rstrip()
                if pin:
                    f["content"] = "\n".join(lines).rstrip() + "\n"
            elif name == "package.json":
                data = json.loads(f["content"])
                deps = {k: v for sec in ("dependencies", "devDependencies") for k, v in (data.get(sec) or {}).items()
                        if isinstance(v, str) and not v.startswith(("file:", "link:", "workspace:", "git", "http"))}
                latest = await _latest_versions("npm", set(deps))
                for sec in ("dependencies", "devDependencies"):
                    for pkg in list((data.get(sec) or {})):
                        if pkg in latest and latest[pkg] is None:
                            problems.append(f"{f['path']}: package '{pkg}' does not exist on npm — use the real package name")
                        elif pin and latest.get(pkg) and pkg in deps:
                            data[sec][pkg] = _pick(latest[pkg], deps[pkg])
                if pin:
                    f["content"] = json.dumps(data, indent=2) + "\n"
        except (ValueError, KeyError, TypeError) as e:     # malformed manifest: leave it for the review
            problems.append(f"{f['path']} could not be read: {e}")
    return problems
