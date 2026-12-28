"""Check local documentation links and reachability from the repository homepage."""

import posixpath
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

from markdown_it import MarkdownIt


def parse(md, text):
    anchors = set()
    links = []
    tokens = md.parse(text)
    for index, token in enumerate(tokens):
        if token.type == "heading_open":
            title = "".join(
                t.content
                for t in tokens[index + 1].children
                if t.type in ("text", "code_inline")
            )
            base = re.sub(r"[^\w \-　]", "", title.lower()).replace(" ", "-")
            slug = base
            suffix = 0
            while slug in anchors:
                suffix += 1
                slug = f"{base}-{suffix}"
            anchors.add(slug)
        if not token.map:
            continue
        line = token.map[0] + 1
        for item in token.children or [token]:
            if item.type in ("link_open", "image"):
                links.append(
                    (line, item.attrGet("href" if item.type == "link_open" else "src"))
                )
            elif item.type in ("html_block", "html_inline"):
                for key, value in re.findall(
                    r"""\b(href|src|id|name)=["']([^"']+)["']""", item.content
                ):
                    if key in ("id", "name"):
                        anchors.add(value)
                    else:
                        links.append((line, value))
    return anchors, links


def check(root):
    md = MarkdownIt().enable("table")
    pages = {
        path.relative_to(root).as_posix(): parse(md, path.read_text(encoding="utf8"))
        for folder in (root, root / "docs", root / "contracts")
        for path in folder.glob("*.md" if folder == root else "**/*.md")
    }
    edges = {p: set() for p in pages}
    errors = []
    for page, (_, links) in pages.items():
        for line, url in links:
            target = urlsplit(url)
            if target.scheme or target.netloc:
                continue
            path = unquote(target.path)
            dest = (
                posixpath.normpath(posixpath.join(posixpath.dirname(page), path))
                if path
                else page
            )
            where = f"{page}:{line}: {url}"
            if (
                dest.startswith(("../", "/"))
                or dest == ".."
                or not (root / dest).exists()
            ):
                errors.append(f"{where} (missing or outside repository)")
                continue
            if (root / dest).is_dir():
                dest = posixpath.join(dest, "README.md")
            if dest in pages:
                if target.fragment and unquote(target.fragment) not in pages[dest][0]:
                    errors.append(f"{where} (unknown anchor)")
                edges[page].add(dest)
    seen = set()
    pending = ["README.md"]
    while pending:
        page = pending.pop()
        if page not in seen:
            seen.add(page)
            pending.extend(edges.get(page, ()))
    if "README.md" not in pages:
        errors.append("Missing README.md")
    for page in sorted(pages.keys() - seen):
        if page.startswith("docs/"):
            errors.append(f"{page}: unreachable from README.md")
    return errors


if __name__ == "__main__":
    failures = check(Path(__file__).resolve().parents[1])
    if failures:
        raise SystemExit("\n".join(failures))
    print("Documentation links and navigation OK")
