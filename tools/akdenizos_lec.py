#!/usr/bin/env python3
"""AkdenizOS Course Standard v2 — Central Validator, Search Indexer, and Site Sync CLI.

Zero external dependencies (Python 3.9+ stdlib only).

Commands:
  validate <repo_dir> [...]       Validate one or more course repos against COURSE-STANDARD.md
  index <repo_dir> [...]          Build search.json (and sync question counts in course.json)
  exam-readme <repo_dir> [...]    Generate clean exams/README.md summary from exams/questions.json
  sync-site <site_dir> --repos-dir <dir>
                                  Sync lec/<slug>/index.html shells & lec/catalog.json in AkdenizOS.github.io
"""
import argparse
import html
import http.server
import json
import pathlib
import re
import socketserver
import subprocess
import sys
import unicodedata
import urllib.parse

VALID_PROGRAMS = {"cse", "aie"}
VALID_EXAMS = {"vize", "final"}
VALID_ITEM_KINDS = {"lesson", "note", "html-note", "questions", "file"}
VALID_Q_EXAMS = {"vize", "final", "butunleme", "quiz", "practice"}
VALID_PAPER_EXAMS = {"vize", "final", "butunleme", "quiz", "practice", "other"}
SLUG_RE = re.compile(r"^[a-z0-9-]+$")
COURSE_SLUG_RE = re.compile(r"^[a-z]{2,5}-[0-9]{3}[a-z0-9-]*$")
COURSE_CODE_RE = re.compile(r"^[A-Z]{2,5} [0-9]{3}[A-Z]?$")
QID_RE = re.compile(r"^[a-zA-Z0-9_-]+$")

ALLOWED_ROOT_DIRS = {"lessons", "exams", "assignments", "resources", ".git", ".github", ".agents", ".claude", ".obsidian"}
ALLOWED_ROOT_FILES = {
    "README.md", "course-info.md", "course.json", "search.json",
    ".gitignore", ".gitattributes", ".DS_Store", "LICENSE",
    "CLAUDE.md", "CLAUDE.local.md", "AGENTS.md", "CONTRIBUTING.md", "progress.md",
}


def strip_html(source: str) -> str:
    source = re.sub(r"<!--.*?-->|<(script|style|svg)\b.*?</\1>", " ", source, flags=re.S)
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", source)).split())


def anchor(title: str) -> str:
    """Anchor id matching reader.js slug()."""
    plain = unicodedata.normalize("NFD", title.replace("I", "ı").replace("İ", "i").lower())
    plain = "".join(c for c in plain if not unicodedata.combining(c)).replace("ı", "i")
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")


def fold_key(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("İ", "i").replace("I", "ı").lower().replace("ı", "i")
    return re.sub(r"[\W_]+", "", text)


def html_sections(source: str):
    source = re.sub(r"<script\b.*?</script>", " ", source, flags=re.S)
    for n, part in enumerate(re.findall(r"<section\b.*?</section>", source, re.S), 1):
        found = re.match(r'<section\b[^>]*\bid="([^"]+)"', part)
        title = re.search(r"<h2\b.*?</h2>", part, re.S)
        yield (
            found[1] if found else f"s{n}",
            strip_html(title[0]) if title else "",
            strip_html(part.replace(title[0], "", 1) if title else part),
        )


def note_sections(source: str):
    source = re.sub(r"<!--.*?-->", " ", source, flags=re.S)
    parts = re.split(r"^(?=## )", source, flags=re.M)
    if len(parts) <= 1:
        body = " ".join(re.sub(r"[*`|#>\[\]]|-{3,}", " ", source).split())
        if body:
            yield "", "", body
        return
    for part in parts[1:]:
        title, _, body = part.partition("\n")
        if not re.sub(r"^#.*$", "", body, flags=re.M).strip():
            continue
        title = re.sub(r"[*`]|^\W+", "", title.split(" · ")[0].replace("## ", "", 1))
        body = re.sub(r"\]\([^)]*\)", " ", body)
        yield anchor(title), title.strip(), " ".join(re.sub(r"[*`|#>\[\]]|-{3,}", " ", body).split())


def item_page(item: dict) -> str:
    kind = item["kind"]
    if kind == "lesson":
        return f"?konu={item['slug']}"
    if kind in ("note", "html-note"):
        return f"?not={item['file']}"
    if kind == "questions":
        return f"?sorular#{item['hash']}" if item.get("hash") else "?sorular"
    return item.get("page", "")


def split_file_ref(ref: str) -> str:
    return ref.split("#", 1)[0].split("?", 1)[0]


def exam_changes(repo: pathlib.Path, base: str) -> list[str]:
    """Check additions against the base tree without imposing a backfill on existing archives."""
    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), *args]).decode()

    root = "exams/archive/"
    old = set(git("ls-tree", "-r", "--name-only", "-z", base, "--", root).split("\0"))
    current = set(git("ls-files", "-co", "--exclude-standard", "-z", "--", root).split("\0"))
    added = {f for f in current - old if pathlib.Path(f).suffix.lower() in
             {".pdf", ".png", ".jpg", ".jpeg", ".webp", ".docx"}}
    bank = repo / "exams/questions.json"
    data = json.loads(bank.read_text(encoding="utf-8")) if bank.exists() else {}
    linked = {split_file_ref(q["paper"]) for q in data.get("questions", []) if q.get("paper")}
    errors = []
    registered = set()
    for paper in data.get("papers", []):
        files = {paper.get("file"), paper.get("solutionFile")} - {None}
        registered.update(files)
        if not files.intersection(added):
            continue
        note = paper.get("note", "").strip()
        if paper.get("solutionFile") and not note:
            errors.append(f"{paper['id']}: describe the solution source in papers[].note")
        if paper.get("file") not in linked and not re.match(r"Arşiv:\s*\S", note):
            errors.append(f"{paper['id']}: link questions via paper or explain the exception in note (Arşiv: ...)")
    for file in sorted(added - registered):
        errors.append(f"{file}: register the exam or solution in papers[]")
    return errors


def validate_repo(repo_dir: pathlib.Path, strict_root: bool = True) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []

    if not repo_dir.is_dir():
        return [f"{repo_dir}: directory not found"], []

    # 1. Root cleanliness
    for req in ("README.md", "course-info.md", "course.json"):
        if not (repo_dir / req).is_file():
            errors.append(f"missing required root file: {req}")

    if (repo_dir / "lab").exists():
        errors.append("forbidden legacy folder 'lab/' exists at repo root (migrate to lessons/ + course.json)")

    for p in sorted(repo_dir.iterdir()):
        name = p.name
        if p.is_dir():
            if name not in ALLOWED_ROOT_DIRS:
                msg = f"non-standard root directory: {name}/"
                (errors if strict_root else warnings).append(msg)
        else:
            if name not in ALLOWED_ROOT_FILES:
                msg = f"non-standard root file: {name}"
                (errors if strict_root else warnings).append(msg)

    for forbidden_script in ("lessons/dizin.py", "lab/dizin.py", "exams/olustur.py"):
        if (repo_dir / forbidden_script).exists():
            errors.append(f"per-repo script should be removed (use central akdenizos_lec.py): {forbidden_script}")

    course_path = repo_dir / "course.json"
    if not course_path.is_file():
        return errors, warnings

    try:
        course = json.loads(course_path.read_text(encoding="utf-8"))
    except Exception as exc:
        errors.append(f"course.json: invalid JSON ({exc})")
        return errors, warnings

    # 2. Validate course.json
    if course.get("version") != 2:
        errors.append("course.json: 'version' must be 2")
    for field in ("code", "slug", "repo", "title", "program", "year", "lead", "parts"):
        if field not in course:
            errors.append(f"course.json: missing required field '{field}'")

    if isinstance(course.get("code"), str) and not COURSE_CODE_RE.match(course["code"]):
        errors.append(f"course.json: invalid code '{course['code']}'")
    if isinstance(course.get("slug"), str) and not COURSE_SLUG_RE.match(course["slug"]):
        errors.append(f"course.json: invalid slug '{course['slug']}'")
    if course.get("program") not in VALID_PROGRAMS:
        errors.append(f"course.json: program must be one of {sorted(VALID_PROGRAMS)}")
    if not isinstance(course.get("year"), int) or not (1 <= course["year"] <= 4):
        errors.append("course.json: year must be integer 1..4")

    lesson_slugs: dict[str, pathlib.Path] = {}
    lesson_files: list[tuple[str, pathlib.Path]] = []
    seen_part_ids: set[str] = set()
    valid_pages: set[str] = {"?sorular", "?pratik=queue", "?pratik=mixed"}

    parts = course.get("parts")
    if not isinstance(parts, list) or not parts:
        errors.append("course.json: 'parts' must be a non-empty array")
        parts = []

    for pi, part in enumerate(parts):
        if not isinstance(part, dict):
            errors.append(f"course.json: parts[{pi}] must be an object")
            continue
        pid = part.get("id")
        if pid:
            if not SLUG_RE.match(pid):
                errors.append(f"course.json: parts[{pi}].id invalid '{pid}'")
            if pid in seen_part_ids:
                errors.append(f"course.json: duplicate part id '{pid}'")
            seen_part_ids.add(pid)
        if not part.get("title"):
            errors.append(f"course.json: parts[{pi}] missing title")
        if "exam" in part and part["exam"] not in VALID_EXAMS:
            errors.append(f"course.json: parts[{pi}].exam must be 'vize' or 'final'")
        items = part.get("items")
        if not isinstance(items, list) or not items:
            errors.append(f"course.json: parts[{pi}].items must be a non-empty array")
            continue

        for ii, item in enumerate(items):
            loc = f"course.json: parts[{pi}].items[{ii}]"
            kind = item.get("kind")
            if kind not in VALID_ITEM_KINDS:
                errors.append(f"{loc}: invalid kind '{kind}'")
                continue
            if not item.get("title"):
                errors.append(f"{loc}: missing title")
            if kind == "lesson":
                slug = item.get("slug", "")
                rel = item.get("file", "")
                if not SLUG_RE.match(slug):
                    errors.append(f"{loc}: invalid lesson slug '{slug}'")
                elif slug in lesson_slugs:
                    errors.append(f"{loc}: duplicate lesson slug '{slug}'")
                if rel != f"lessons/{slug}.html":
                    errors.append(f"{loc}: lesson file must be 'lessons/{slug}.html', got '{rel}'")
                fpath = repo_dir / rel
                if not fpath.is_file():
                    errors.append(f"{loc}: missing lesson file '{rel}'")
                else:
                    lesson_slugs[slug] = fpath
                    lesson_files.append((slug, fpath))
                valid_pages.add(f"?konu={slug}")
            elif kind in ("note", "html-note"):
                rel = item.get("file", "")
                if not rel or not (repo_dir / rel).is_file():
                    errors.append(f"{loc}: missing note file '{rel}'")
                if kind == "note" and not rel.endswith(".md"):
                    errors.append(f"{loc}: kind 'note' must point to .md file, got '{rel}'")
                if kind == "html-note" and not rel.endswith(".html"):
                    errors.append(f"{loc}: kind 'html-note' must point to .html file, got '{rel}'")
                for lang in item.get("langs", []):
                    lf = lang.get("file", "")
                    if not lf or not (repo_dir / lf).is_file():
                        errors.append(f"{loc}: missing langs file '{lf}'")
                valid_pages.add(f"?not={rel}")
            elif kind == "questions":
                if not course.get("questions"):
                    errors.append(f"{loc}: kind 'questions' requires top-level 'questions' path")
                valid_pages.add(item_page(item))
            elif kind == "file":
                rel = item.get("file", "")
                if not rel or not (repo_dir / split_file_ref(rel)).is_file():
                    errors.append(f"{loc}: missing file '{rel}'")

    for group_field in ("resources", "assignments"):
        for idx, entry in enumerate(course.get(group_field, [])):
            rel = entry.get("file", "")
            if not rel or not (repo_dir / split_file_ref(rel)).is_file():
                errors.append(f"course.json: {group_field}[{idx}] missing file '{rel}'")

    # Check start.page
    start = course.get("start")
    if start:
        sp = start.get("page", "")
        if not sp:
            errors.append("course.json: start.page is empty")
        elif sp.startswith("?konu="):
            target_slug = sp.split("=", 1)[1].split("#", 1)[0]
            if target_slug not in lesson_slugs:
                errors.append(f"course.json: start.page '{sp}' targets unknown lesson slug '{target_slug}'")
        elif sp.startswith("?not="):
            target_file = sp.split("=", 1)[1].split("#", 1)[0]
            if not (repo_dir / target_file).is_file():
                errors.append(f"course.json: start.page '{sp}' targets missing file '{target_file}'")
        elif sp.startswith("?sorular"):
            if not course.get("questions"):
                errors.append("course.json: start.page targets '?sorular' without 'questions' file")

    # 3. Validate exams/questions.json (if declared or present)
    q_ids: set[str] = set()
    q_topic_ids: set[str] = set()
    q_group_ids: set[str] = set()
    q_rel = course.get("questions")
    if not q_rel and (repo_dir / "exams/questions.json").is_file():
        warnings.append("exams/questions.json exists but is not referenced in course.json['questions']")
    if q_rel:
        q_path = repo_dir / q_rel
        if not q_path.is_file():
            errors.append(f"course.json: questions file not found: {q_rel}")
        else:
            try:
                qdata = json.loads(q_path.read_text(encoding="utf-8"))
            except Exception as exc:
                errors.append(f"{q_rel}: invalid JSON ({exc})")
                qdata = None

            if isinstance(qdata, dict):
                if qdata.get("version") != 2:
                    errors.append(f"{q_rel}: 'version' must be 2")
                if not isinstance(qdata.get("papers"), list):
                    errors.append(f"{q_rel}: 'papers' must be a list")
                if not isinstance(qdata.get("questions"), list):
                    errors.append(f"{q_rel}: 'questions' must be a list")

                sources_map = qdata.get("sources", {})
                for gi, g in enumerate(qdata.get("groups", [])):
                    gid = g.get("id", "")
                    if not SLUG_RE.match(gid):
                        errors.append(f"{q_rel}: groups[{gi}].id invalid '{gid}'")
                    elif gid in q_group_ids:
                        errors.append(f"{q_rel}: duplicate group id '{gid}'")
                    q_group_ids.add(gid)

                for ti, t in enumerate(qdata.get("topics", [])):
                    tid = t.get("id", "")
                    if not SLUG_RE.match(tid):
                        errors.append(f"{q_rel}: topics[{ti}].id invalid '{tid}'")
                    elif tid in q_topic_ids:
                        errors.append(f"{q_rel}: duplicate topic id '{tid}'")
                    q_topic_ids.add(tid)
                    if t.get("lesson") and t["lesson"] not in lesson_slugs:
                        warnings.append(f"{q_rel}: topic '{tid}' references lesson '{t['lesson']}' not in course.json")
                    if t.get("note") and not (repo_dir / split_file_ref(t["note"])).is_file():
                        errors.append(f"{q_rel}: topic '{tid}' references missing note '{t['note']}'")

                paper_ids: set[str] = set()
                for pi, paper in enumerate(qdata.get("papers", [])):
                    pid = paper.get("id", "")
                    if not SLUG_RE.match(pid):
                        errors.append(f"{q_rel}: papers[{pi}].id invalid '{pid}'")
                    elif pid in paper_ids:
                        errors.append(f"{q_rel}: duplicate paper id '{pid}'")
                    paper_ids.add(pid)
                    if paper.get("exam") and paper["exam"] not in VALID_PAPER_EXAMS:
                        errors.append(f"{q_rel}: papers[{pi}].exam invalid '{paper['exam']}'")
                    for fk in ("file", "solutionFile"):
                        if paper.get(fk) and not (repo_dir / split_file_ref(paper[fk])).is_file():
                            errors.append(f"{q_rel}: papers[{pi}].{fk} missing file '{paper[fk]}'")

                seen_mcq: dict[tuple[str, str], str] = {}
                for qi, q in enumerate(qdata.get("questions", [])):
                    qid = q.get("id", "")
                    loc = f"{q_rel}: questions[{qi}] ({qid or '?'})"
                    if not QID_RE.match(qid):
                        errors.append(f"{loc}: invalid id '{qid}'")
                    elif qid in q_ids:
                        errors.append(f"{loc}: duplicate question id '{qid}'")
                    q_ids.add(qid)

                    qtype = q.get("type")
                    if qtype not in ("mcq", "open"):
                        errors.append(f"{loc}: type must be 'mcq' or 'open'")

                    if q.get("group") and q_group_ids and q["group"] not in q_group_ids:
                        errors.append(f"{loc}: unknown group '{q['group']}'")

                    topics = q.get("topics")
                    if not isinstance(topics, list) or not topics:
                        errors.append(f"{loc}: 'topics' must be a non-empty array")
                    else:
                        for tid in topics:
                            if not SLUG_RE.match(tid):
                                errors.append(f"{loc}: invalid topic id '{tid}'")
                            elif q_topic_ids and tid not in q_topic_ids and tid not in lesson_slugs:
                                errors.append(f"{loc}: unknown topic '{tid}'")

                    if q.get("exam") and q["exam"] not in VALID_Q_EXAMS:
                        errors.append(f"{loc}: invalid exam '{q['exam']}'")

                    if q.get("image") and not (repo_dir / split_file_ref(q["image"])).is_file():
                        errors.append(f"{loc}: missing image '{q['image']}'")
                    if q.get("paper") and not (repo_dir / split_file_ref(q["paper"])).is_file():
                        errors.append(f"{loc}: missing paper '{q['paper']}'")

                    if q.get("sources") and sources_map:
                        unknown_src = set(q["sources"]) - set(sources_map)
                        if unknown_src:
                            errors.append(f"{loc}: unknown sources {sorted(unknown_src)}")

                    if qtype == "mcq":
                        opts = q.get("options")
                        ans = q.get("answer")
                        if not q.get("stem"):
                            errors.append(f"{loc}: mcq requires 'stem'")
                        if not isinstance(opts, list) or len(opts) < 2:
                            errors.append(f"{loc}: mcq requires at least 2 options")
                        else:
                            if len({o.strip().casefold() for o in opts}) != len(opts):
                                errors.append(f"{loc}: mcq options must be distinct")
                            if not isinstance(ans, int) or not (0 <= ans < len(opts)):
                                errors.append(f"{loc}: mcq answer index out of range")
                            else:
                                dup_key = (fold_key(q.get("stem", "")), fold_key(opts[ans]))
                                if dup_key in seen_mcq:
                                    errors.append(f"{loc}: duplicate MCQ of '{seen_mcq[dup_key]}'")
                                seen_mcq[dup_key] = qid
                    elif qtype == "open":
                        if not (q.get("image") or q.get("stem") or q.get("stemHtml") or q.get("summary")):
                            errors.append(f"{loc}: open question requires at least one of image, stem, stemHtml, summary")

    # 4. Validate lessons/*.html files
    if (repo_dir / "lessons").is_dir():
        unlisted_html = {
            p.stem for p in (repo_dir / "lessons").glob("*.html")
            if p.stem not in lesson_slugs
        }
        # Only warn for untracked/scratch html files; error if git-tracked would be checked separately.
        for stem in sorted(unlisted_html):
            warnings.append(f"lessons/{stem}.html exists on disk but is not listed in course.json")

    for slug, fpath in lesson_files:
        src = fpath.read_text(encoding="utf-8")
        rel = f"lessons/{slug}.html"
        if '<article class="lesson"' not in src and "<article class='lesson'" not in src:
            errors.append(f"{rel}: missing <article class=\"lesson\">")
        if '<header class="lesson-head"' not in src and "<header class='lesson-head'" not in src:
            errors.append(f"{rel}: missing <header class=\"lesson-head\">")
        src_no_script = re.sub(r"<script\b.*?</script>", " ", src, flags=re.S)
        if re.search(r"^\s*<!DOCTYPE\b|<html\b", src_no_script, re.I):
            errors.append(f"{rel}: lesson fragment must not contain <!DOCTYPE> or <html> wrapper")

        # Check duplicate quiz IDs within the lesson
        quiz_ids = re.findall(r'<div\b[^>]*class="[^"]*\bquiz\b[^"]*"[^>]*\bid="([^"]+)"', src_no_script)
        quiz_ids += re.findall(r'<div\b[^>]*\bid="([^"]+)"[^>]*class="[^"]*\bquiz\b[^"]*"', src_no_script)
        seen_q: set[str] = set()
        for qid in quiz_ids:
            if qid in seen_q:
                errors.append(f"{rel}: duplicate quiz id '{qid}'")
            seen_q.add(qid)

        # Check data-exam-ref references
        for ref_id in re.findall(r'data-exam-ref="([^"]+)"', src_no_script):
            if ref_id not in q_ids:
                errors.append(f"{rel}: data-exam-ref=\"{ref_id}\" not found in {q_rel or 'exams/questions.json'}")

        # Check relative src attributes (images) outside script blocks (ignore data-src)
        for img_src in re.findall(r'(?<![-\w])src="([^"]+)"', src_no_script):
            if re.match(r"^(https?:|data:|//)", img_src):
                continue
            target = (fpath.parent / split_file_ref(img_src)).resolve()
            if not target.is_file():
                errors.append(f"{rel}: broken relative src '{img_src}'")

        # Check relative hrefs to .html lessons (ignore data-href)
        for href in re.findall(r'(?<![-\w])href="([^"]+)"', src_no_script):
            if re.match(r"^(#|https?:|mailto:|\?)", href):
                continue
            base = split_file_ref(href)
            if base in ("", "./", "../"):
                continue
            if base.endswith(".html"):
                if base.startswith("lessons/"):
                    target_slug = pathlib.Path(base).stem
                else:
                    target_slug = pathlib.Path(base).stem
                if target_slug not in lesson_slugs and not (fpath.parent / base).is_file():
                    warnings.append(f"{rel}: relative html link '{href}' does not match any lesson slug")

    # 5. Check search.json exists and is valid JSON array
    search_path = repo_dir / "search.json"
    if not search_path.is_file():
        errors.append("missing search.json (run: akdenizos_lec.py index <repo>)")
    else:
        try:
            sdata = json.loads(search_path.read_text(encoding="utf-8"))
            if not isinstance(sdata, list):
                errors.append("search.json: must be a JSON array")
        except Exception as exc:
            errors.append(f"search.json: invalid JSON ({exc})")

    return errors, warnings


def build_index(repo_dir: pathlib.Path) -> int:
    course_path = repo_dir / "course.json"
    course = json.loads(course_path.read_text(encoding="utf-8"))
    rows: list[list[str]] = []

    for part in course.get("parts", []):
        for item in part.get("items", []):
            kind = item.get("kind")
            if kind == "lesson":
                rel = item["file"]
                source = (repo_dir / rel).read_text(encoding="utf-8")
                page = f"?konu={item['slug']}"
                for sid, title, body in html_sections(source):
                    rows.append([item["title"], title, f"{page}#{sid}", body])
            elif kind == "note":
                rel = item["file"]
                source = (repo_dir / rel).read_text(encoding="utf-8")
                page = f"?not={rel}"
                for sid, title, body in note_sections(source):
                    addr = f"{page}#{sid}" if sid else page
                    rows.append([item["title"], title or item["title"], addr, body])
            elif kind == "html-note":
                rel = item["file"]
                source = (repo_dir / rel).read_text(encoding="utf-8")
                page = f"?not={rel}"
                for sid, title, body in html_sections(source):
                    rows.append([item["title"], title, f"{page}#{sid}", body])

    q_rel = course.get("questions")
    if q_rel and (repo_dir / q_rel).is_file():
        qdata = json.loads((repo_dir / q_rel).read_text(encoding="utf-8"))
        for q in qdata.get("questions", []):
            if q.get("type") == "mcq":
                title = q.get("stem", "")
                body = " · ".join(q.get("options", []))
                rows.append(["Soru", title, f"?sorular#{q['id']}", body])
            else:
                title = q.get("label") or q.get("summary") or q["id"]
                body_parts = [q.get("summary", ""), strip_html(q.get("stem") or q.get("stemHtml") or "")]
                body = " ".join(p for p in body_parts if p).strip()
                rows.append(["Çıkmış Soru", title, f"?sorular#{q['id']}", body])

        # Sync question counts on kind=="questions" menu items if group matches hash
        group_counts: dict[str, int] = {}
        topic_counts: dict[str, int] = {}
        for q in qdata.get("questions", []):
            if q.get("group"):
                group_counts[q["group"]] = group_counts.get(q["group"], 0) + 1
            for t in q.get("topics", []):
                topic_counts[t] = topic_counts.get(t, 0) + 1
        changed = False
        for part in course.get("parts", []):
            for item in part.get("items", []):
                if item.get("kind") == "questions" and item.get("hash") in group_counts:
                    c = group_counts[item["hash"]]
                    if item.get("count") != c:
                        item["count"] = c
                        changed = True
        if changed:
            course_path.write_text(json.dumps(course, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    out = "[\n" + ",\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n]\n"
    (repo_dir / "search.json").write_text(out, encoding="utf-8")
    return len(rows)


def generate_exam_readme(repo_dir: pathlib.Path) -> bool:
    course = json.loads((repo_dir / "course.json").read_text(encoding="utf-8"))
    q_rel = course.get("questions")
    if not q_rel or not (repo_dir / q_rel).is_file():
        return False
    qdata = json.loads((repo_dir / q_rel).read_text(encoding="utf-8"))
    slug = course["slug"]
    code = course["code"]
    lines = [
        f"# {code} — Sınav Arşivi ve Soru Bankası",
        "",
        f"Etkileşimli görünüm: [akdenizos.org/lec/{slug}/?sorular](https://akdenizos.org/lec/{slug}/?sorular)",
        "",
    ]
    papers = qdata.get("papers", [])
    if papers:
        lines += ["## Sınav Kâğıtları Arşivi", "", "| Sınav | Tür | Dosya | Çözüm | Not |", "|---|---|---|---|---|"]
        for p in papers:
            f_link = f"[{pathlib.Path(p['file']).name}](../{p['file']})"
            s_link = f"[{pathlib.Path(p['solutionFile']).name}](../{p['solutionFile']})" if p.get("solutionFile") else "—"
            lines.append(f"| {p['title']} | {p.get('exam', '—')} | {f_link} | {s_link} | {p.get('note', '—')} |")
        lines.append("")

    questions = qdata.get("questions", [])
    if questions:
        mcq_n = sum(1 for q in questions if q.get("type") == "mcq")
        open_n = sum(1 for q in questions if q.get("type") == "open")
        lines += [
            "## Soru Bankası Özeti",
            "",
            f"Toplam **{len(questions)}** soru ({mcq_n} çoktan seçmeli, {open_n} klasik/görselli). Tüm sorular tek kaynak olan [`questions.json`](questions.json) dosyasındadır.",
            "",
        ]
        if qdata.get("groups"):
            lines += ["| Grup | Soru | Açıklama |", "|---|---:|---|"]
            for g in qdata["groups"]:
                cnt = sum(1 for q in questions if q.get("group") == g["id"])
                lines.append(f"| [{g['title']}](https://akdenizos.org/lec/{slug}/?sorular#{g['id']}) | {cnt} | {g.get('note', '—')} |")
            lines.append("")

    (repo_dir / "exams/README.md").write_text("\n".join(lines), encoding="utf-8")
    return True


LEC_COURSE_SHELL = """<!DOCTYPE html>
<html lang="tr">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <meta name="description" content="{desc}" />
  <meta name="theme-color" content="#F4F1EB" />
  <title>{code} · {title} · AkdenizOS Lec</title>
  <link rel="icon" href="../../favicon.svg?palm" type="image/svg+xml" />
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;700&display=swap" rel="stylesheet" />
  <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/KaTeX/0.16.9/katex.min.css" />
  <script src="https://cdnjs.cloudflare.com/ajax/libs/KaTeX/0.16.9/katex.min.js"></script>
  <script src="https://cdnjs.cloudflare.com/ajax/libs/KaTeX/0.16.9/contrib/auto-render.min.js"></script>
  <link rel="stylesheet" href="../../assets/css/main.css" />
  <link rel="stylesheet" href="../assets/lec.css?v={v}" />
  <script>try{{var t=localStorage.getItem("lec:theme")||localStorage.getItem("lab:theme");document.documentElement.dataset.theme=t||(matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light");var s=localStorage.getItem("lec:sidebar")||localStorage.getItem("lab:sidebar");if(s==='"closed"')document.documentElement.dataset.menu="closed"}}catch(e){{}}</script>
</head>
<body>
<div class="page-shell">
  <nav class="navbar" aria-label="Ana gezinme">
    <div class="navbar__inner">
      <a href="../../" class="navbar__brand" aria-label="AkdenizOS — ana sayfa">
        <svg width="28" height="28" viewBox="0 0 48 48" aria-hidden="true"><use href="../../assets/brand/mark.svg#akdenizos-mark"></use></svg>
        AkdenizOS
      </a>
    </div>
  </nav>

  <div class="lab-shell">
    <div class="progress-top"><i></i></div>
    <div class="lab-crumbs"><a href="../">Dersler</a> / <a href="./">{code} · {title}</a></div>
    <div class="lesson-grid">
      <aside class="toc">
        <details open>
          <summary>Menü</summary>
          <nav id="toc-list" aria-label="Ders menüsü"></nav>
        </details>
      </aside>

      <main data-reader data-course="{slug}"><p role="status">Yükleniyor…</p></main>
    </div>
  </div>
</div>
<script src="../../assets/js/search-data.js?v={v}"></script>
<script src="../courses-data.js?v={v}"></script>
<script src="../assets/lec.js?v={v}"></script>
<script src="../assets/reader.js?v={v}"></script>
</body>
</html>
"""


def sync_site(site_dir: pathlib.Path, repos_dirs: list[pathlib.Path], asset_version: int = 31) -> int:
    existing_path = site_dir / "lec" / "courses.json"
    by_slug: dict[str, dict] = {}
    if existing_path.is_file():
        for entry in json.loads(existing_path.read_text(encoding="utf-8")):
            by_slug[entry["slug"]] = entry

    for repos_dir in repos_dirs:
        if not repos_dir.is_dir():
            continue
        for p in sorted(repos_dir.iterdir()):
            cj = p / "course.json"
            if not cj.is_file():
                continue
            c = json.loads(cj.read_text(encoding="utf-8"))
            slug = c["slug"]
            by_slug[slug] = {
                "slug": slug,
                "repo": c["repo"],
                "code": c["code"],
                "title": c["title"],
                "program": c["program"],
                "year": c["year"],
                "desc": c["lead"],
                "hasQuestions": bool(c.get("questions")),
            }

    courses = sorted(by_slug.values(), key=lambda x: (x["program"], x["year"], x["slug"]))
    for entry in courses:
        shell_dir = site_dir / "lec" / entry["slug"]
        shell_dir.mkdir(parents=True, exist_ok=True)
        shell_html = LEC_COURSE_SHELL.format(
            desc=html.escape(f"{entry['code']} {entry['title']}: {entry['desc']}", quote=True),
            code=html.escape(entry["code"]),
            title=html.escape(entry["title"]),
            slug=html.escape(entry["slug"]),
            v=asset_version,
        )
        (shell_dir / "index.html").write_text(shell_html, encoding="utf-8")

    (site_dir / "lec" / "courses.json").write_text(
        json.dumps(courses, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (site_dir / "lec" / "courses-data.js").write_text(
        "/* Auto-generated by akdenizos_lec.py sync-site — do not edit by hand. */\n"
        "window.AKDENIZ_COURSES = " + json.dumps(courses, ensure_ascii=False, indent=2) + ";\n",
        encoding="utf-8",
    )
    return len(courses)


def main() -> int:
    parser = argparse.ArgumentParser(description="AkdenizOS Course Standard v2 CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_val = sub.add_parser("validate", help="Validate one or more course repos")
    p_val.add_argument("repos", nargs="+", type=pathlib.Path)
    p_val.add_argument("--allow-extra-root", action="store_true")

    p_val.add_argument("--exam-base", help="Git revision before adding exam files")

    p_idx = sub.add_parser("index", help="Build search.json for one or more course repos")
    p_idx.add_argument("repos", nargs="+", type=pathlib.Path)

    p_er = sub.add_parser("exam-readme", help="Generate exams/README.md from exams/questions.json")
    p_er.add_argument("repos", nargs="+", type=pathlib.Path)

    p_sync = sub.add_parser("sync-site", help="Sync lec/<slug>/index.html, lec/courses.json and lec/courses-data.js")
    p_sync.add_argument("site_dir", type=pathlib.Path)
    p_sync.add_argument("--repos-dir", action="append", required=True, type=pathlib.Path)
    p_sync.add_argument("--version", type=int, default=31)

    p_srv = sub.add_parser("serve", help="Run local dev server mounting site at / and local course repos at /_repos/")
    p_srv.add_argument("site_dir", type=pathlib.Path)
    p_srv.add_argument("--repos-dir", action="append", required=True, type=pathlib.Path)
    p_srv.add_argument("--port", type=int, default=8765)

    args = parser.parse_args()

    if args.cmd == "validate":
        total_err = 0
        for repo in args.repos:
            errs, warns = validate_repo(repo, strict_root=not args.allow_extra_root)
            if args.exam_base and not errs:
                errs.extend(exam_changes(repo, args.exam_base))
            print(f"=== {repo.name} ===")
            for w in warns:
                print(f"  WARN: {w}")
            for e in errs:
                print(f"  ERROR: {e}")
            if not errs:
                print(f"  OK ({len(warns)} warnings)")
            total_err += len(errs)
        return 1 if total_err else 0

    if args.cmd == "index":
        for repo in args.repos:
            n = build_index(repo)
            print(f"{repo.name}: search.json ({n} entries)")
        return 0

    if args.cmd == "exam-readme":
        for repo in args.repos:
            ok = generate_exam_readme(repo)
            print(f"{repo.name}: exams/README.md {'updated' if ok else 'skipped'}")
        return 0

    if args.cmd == "sync-site":
        n = sync_site(args.site_dir, args.repos_dir, args.version)
        print(f"Synced {n} courses into {args.site_dir / 'lec'}")
        return 0

    if args.cmd == "serve":
        site_root = args.site_dir.resolve()
        repos_roots = [d.resolve() for d in args.repos_dir]

        class DualHandler(http.server.SimpleHTTPRequestHandler):
            def translate_path(self, path):
                clean = urllib.parse.unquote(path.split("?", 1)[0].split("#", 1)[0])
                if clean.startswith("/_repos/"):
                    rel = clean[len("/_repos/"):].lstrip("/")
                    for rr in repos_roots:
                        cand = rr / rel
                        if cand.exists():
                            return str(cand)
                    return str(repos_roots[0] / rel)
                p = site_root / clean.lstrip("/")
                return str(p / "index.html") if p.is_dir() else str(p)

        socketserver.TCPServer.allow_reuse_address = True
        with socketserver.TCPServer(("127.0.0.1", args.port), DualHandler) as httpd:
            print(f"Serving AkdenizOS Lec locally: http://127.0.0.1:{args.port}/lec/cse-301/?local=1")
            try:
                httpd.serve_forever()
            except KeyboardInterrupt:
                pass
        return 0

    return 0


if __name__ == "__main__":
    sys.exit(main())
