"""Check local documentation links and run guide examples without invoking a shell."""

import json
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import unquote, urlsplit


def check_links(root):
    root = root.resolve()
    pages = [root / "README.md", *(root / "docs").rglob("*.md"), *(root / "integrations").rglob("*.md")]
    links = []
    anchors = {}
    for page in pages:
        body = re.sub(r"^```.*?^```[ \t]*$", "", page.read_text(encoding="utf-8"), flags=re.M | re.S)
        anchors[page.resolve()] = {
            re.sub(r"[^\w -]", "", title.lower()).replace(" ", "-")
            for title in re.findall(r"^#+ (.+)$", body, re.M)
        }
        for link in re.findall(r"\]\(([^)\s]+)\)", body):
            url = urlsplit(link)
            if not url.scheme and not url.netloc:
                target = page.parent / unquote(url.path) if url.path else page
                links.append((page, link, target.resolve(), unquote(url.fragment)))
    errors = [f"{page.relative_to(root)} -> {link}" for page, link, target, anchor in links
              if not target.is_relative_to(root) or not target.exists()
              or (anchor and target.suffix == ".md" and anchor not in anchors.get(target, set()))]
    if errors:
        raise ValueError("Broken documentation links:\n" + "\n".join(errors))
    print(f"Checked {len(links)} local links in {len(pages)} Markdown files")


def check_examples(root, binary, project):
    shutil.copytree(root / "tests/fixtures/opencode", project)
    for path, source in {
        "lib/cache.h": "class Cache { public: static void clear() {} };",
        "app/main.cpp": "int main() { return 0; }",
        "src/api.py": "def answer(): pass",
        "docs/example.py": "example = 1",
    }.items():
        file = project / path
        file.parent.mkdir(exist_ok=True)
        file.write_text(source, encoding="utf-8")

    def run(args, stdin=None):
        result = subprocess.run([binary, *args], input=stdin or b"", cwd=project,
                                capture_output=True, timeout=10, check=True)
        if result.stderr:
            raise ValueError((args, result.stderr))
        if "search" not in args and "call" not in args:
            if result.stdout:
                raise ValueError((args, result.stdout))
            return
        data = json.loads(result.stdout)
        options = json.loads(stdin) if stdin else {}
        operation = args[args.index("search") + 1] if "search" in args else options.get("operation")
        if (data.get("status", "complete") not in ("complete", "planned", "empty")
                or data.get("incomplete") or data.get("diagnostics") or data.get("valid") is False):
            raise ValueError((args, data))
        if operation and data["plan"]["operation"] != operation:
            raise ValueError(data)
        if "structural_search" in args:
            names = {capture["text"] for hit in data["matches"] for capture in hit["captures"]}
            expected = "example" if "docs" in args else "answer"
            if expected not in names:
                raise ValueError(data)
        if "batch_search" in args and {item["id"] for item in data["items"] if item["matches"]} != {"functions", "classes"}:
            raise ValueError(data)
        if "query_validate" in args and "leadingWildcard" not in data["explanation"]["patterns"][0]["warnings"]:
            raise ValueError(data)
        if operation == "node_at" and data["evidence"]["node"]["text"] != "refresh":
            raise ValueError(data)
        if operation == "metrics" and not data["evidence"]["totals"]["functions"]:
            raise ValueError(data)

    user = root / "docs/user"
    cli = root / "integrations/opencode-v2/.opencode/skills/structural-search/references/cli-call.md"
    for page, expected in [(user / "README.md", (2, 0)), (user / "tools.md", (16, 6)), (cli, (8, 0))]:
        text = page.read_text(encoding="utf-8")
        commands = [line for block in re.findall(r"^```sh\n(.*?)^```$", text, re.M | re.S)
                    for line in block.splitlines() if line.startswith(("treemcp ", "echo "))]
        objects = re.findall(r"^```json\n(.*?)^```$", text, re.M | re.S)
        if (len(commands), len(objects)) != expected:
            raise ValueError(f"Review example coverage in {page}")
        for line in commands:
            pipe, _, command = line.rpartition("| ")
            words = shlex.split(command)
            if words[0] != "treemcp":
                raise ValueError(line)
            args = [str(project) if w in ("$project_root", "$PWD/tests/fixtures/opencode", "/project") else w
                    for w in words[1:]]
            run(args, shlex.split(pipe)[1].encode() if pipe else None)
        for block in objects:
            args = json.loads(block)
            args.pop("projectRoot", None)
            tool = "symbol_search" if "operation" in args else "batch_search" if "queries" in args else "structural_search"
            run(["call", tool, "--args", "-"], json.dumps(args).encode())


if __name__ == "__main__":
    checkout = Path(__file__).resolve().parents[1]
    check_links(checkout)
    with tempfile.TemporaryDirectory() as tmp:
        check_examples(checkout, Path(sys.argv[1]).resolve(), Path(tmp) / "example project")
