"""Render the repository README as a portable static GitHub Pages site."""

import os
from pathlib import Path
import re
from shutil import copyfile
from urllib.parse import urlsplit

from markdown_it import MarkdownIt

from check_docs import check_links, project_version


ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "https://github.com/sigdev2/treemcp"
OUTPUT = ROOT / "build/pages"


def render():
    revision = os.environ.get("GITHUB_SHA") or f"v{project_version(ROOT)}"
    markdown = MarkdownIt("commonmark").enable("table")
    tokens = markdown.parse((ROOT / "README.md").read_text(encoding="utf-8"))
    for index, token in enumerate(tokens):
        if token.type == "heading_open":
            title = tokens[index + 1].content.lower()
            token.attrSet("id", re.sub(r"[^\w -]", "", title).replace(" ", "-"))
        for child in token.children or []:
            if child.type != "link_open":
                continue
            href = child.attrGet("href")
            url = urlsplit(href)
            if url.path and not url.scheme and not url.netloc:
                child.attrSet("href", f"{REPOSITORY}/blob/{revision}/{href}")
    body = markdown.renderer.render(tokens, markdown.options, {})
    template = (ROOT / "site/index.html").read_text(encoding="utf-8")
    page = template.replace("<!-- README -->", body)
    for anchor in re.findall(r'href="#([^"]+)"', page):
        if f'id="{anchor}"' not in page:
            raise ValueError(f"Missing site anchor: {anchor}")
    return page


def main():
    check_links(ROOT)
    page = render()
    (OUTPUT / "assets").mkdir(parents=True, exist_ok=True)
    for name in ("TreeMCP-logo.png", "TreeMCP-icon.ico"):
        copyfile(ROOT / "assets" / name, OUTPUT / "assets" / name)
    copyfile(ROOT / "site/style.css", OUTPUT / "style.css")
    (OUTPUT / "index.html").write_text(page, encoding="utf-8")
    print(f"Built {OUTPUT / 'index.html'}")


if __name__ == "__main__":
    main()
