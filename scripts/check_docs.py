"""Check local documentation links and run guide examples without invoking a shell."""

import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import unquote, urlsplit


REPOSITORY = "https://github.com/sigdev2/treemcp"


def project_version(root):
    cmake = (root / "CMakeLists.txt").read_text(encoding="utf-8")
    return re.search(r"project\(treemcp VERSION ([0-9.]+) ", cmake)[1]


def check_versions(page, text, version, *, packaged=False):
    # Third-party dependencies can have unrelated tags in their URLs.
    pattern = r"(?:\btreemcp[ -]v?|(?<![\w/.-])v|refs/tags/v)(\d+\.\d+\.\d+)\b"
    for found in re.findall(pattern, text, re.I):
        if found != version:
            raise ValueError(f"{page}: expected TreeMCP {version}, found {found}")
    urls = r"""https?://(?:github\.com|raw\.githubusercontent\.com)/sigdev2/treemcp/[^\s)'"`<>]+"""
    for url in re.findall(urls, text, re.I):
        if url.startswith((f"{REPOSITORY}/issues", f"{REPOSITORY}/security/")):
            continue
        if packaged and url.startswith(f"{REPOSITORY}/blob/v{version}/"):
            continue
        releases = f"{REPOSITORY}/releases"
        if (url in (f"{releases}?q=tag%3Av{version}", f"{releases}/tag/v{version}")
                or url.startswith(f"{releases}/download/v{version}/")):
            continue
        raise ValueError(f"{page}: use a relative link or the matching TreeMCP release for {url}")


def check_links(root, *, package_version=None):
    root = root.resolve()
    version = package_version or project_version(root)
    for template in (root / ".github/ISSUE_TEMPLATE").glob("*.yml"):
        check_versions(template.relative_to(root), template.read_text(encoding="utf-8"), version)
    pages = [*root.glob("*.md"), *(root / ".github").rglob("*.md"),
             *(root / "docs").rglob("*.md"), *(root / "integrations").rglob("*.md")]
    links = []
    anchors = {}
    for page in pages:
        text = page.read_text(encoding="utf-8")
        check_versions(page.relative_to(root), text, version, packaged=package_version is not None)
        body = re.sub(r"^```.*?^```[ \t]*$", "", text, flags=re.M | re.S)
        anchors[page.resolve()] = {
            re.sub(r"[^\w -]", "", title.lower()).replace(" ", "-")
            for title in re.findall(r"^#+ (.+)$", body, re.M)
        }
        for link in re.findall(r"\]\(([^)\s]+)\)", body) + re.findall(r'<img\s+[^>]*src="([^"]+)"', body):
            url = urlsplit(link)
            if not url.scheme and not url.netloc:
                target = page.parent / unquote(url.path) if url.path else page
                resolved = target.resolve()
                # A case-insensitive Windows checkout can mask a broken GitHub path.
                if resolved.as_posix() != Path(os.path.abspath(target)).as_posix():
                    raise ValueError(f"{page.relative_to(root)}: check path spelling for {link}")
                links.append((page, link, resolved, unquote(url.fragment)))
    errors = [f"{page.relative_to(root)} -> {link}" for page, link, target, anchor in links
              if not target.is_relative_to(root) or not target.exists()
              or (anchor and target.suffix == ".md" and anchor not in anchors.get(target, set()))]
    if errors:
        raise ValueError("Broken documentation links:\n" + "\n".join(errors))
    print(f"Checked {len(links)} links in {len(pages)} Markdown files")


def check_examples(root, binary, project):
    # The README repeats the verified installers and OpenCode launch commands.
    readme = (root / "README.md").read_text(encoding="utf-8")
    for guide, shells in (("install.md", ("powershell", "bash")), ("opencode.md", ("powershell", "sh"))):
        text = (root / "docs/user" / guide).read_text(encoding="utf-8")
        for shell in shells:
            block, = re.findall(rf"^```{shell}\n.*?^```$", text, re.M | re.S)
            if block not in readme:
                raise ValueError(f"Update the README {shell} command to match {guide}")

    shutil.copytree(root / "tests/fixtures/opencode", project)
    for path, source in {
        "lib/cache.h": "class Cache { public: static void clear() {} };",
        "lib/reset.cpp": "void reset() { Cache::clear(); }",
        "app/main.cpp": "int leaf(){ return 0; } int run(){ return leaf(); } int main(){ return run(); }",
        "src/api.py": "from src.worker import Worker\ndef answer(): Worker.refresh(None)\n",
        "checks/api.py": "def refresh(): pass\n",
        "checks/test_api.py": "from checks.api import refresh\ndef helper(): refresh()\ndef test_ui(): helper()\n",
        "docs/example.py": "example = 1",
    }.items():
        file = project / path
        file.parent.mkdir(exist_ok=True)
        file.write_text(source, encoding="utf-8")

    with (project / "src/worker.py").open("a", encoding="utf-8") as worker:
        worker.write("\nimport sys\nplatform = sys.platform\n")

    functions = {("src/worker.py", "refresh"), ("src/task.py", "dispatch"), ("src/api.py", "answer")}
    classes = {("src/worker.py", "Worker")}

    def captures(item):
        return {(hit.get("path"), cap["text"]) for hit in item["matches"] for cap in hit["captures"]}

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
        if (data.get("status", "complete") != ("planned" if options.get("dryRun") else "complete")
                or data.get("incomplete") or data.get("diagnostics") or data.get("valid") is False):
            raise ValueError((args, data))
        if operation and data["plan"]["operation"] != operation:
            raise ValueError(data)
        if "structural_search" in args:
            if "source" in options:
                if [c["text"] for m in data["matches"] for c in m["captures"]] != ["answer"]:
                    raise ValueError(data)
            elif captures(data) != ({("docs/example.py", "example")} if "docs" in args else functions):
                raise ValueError(data)
        if "batch_search" in args:
            if {item["id"]: captures(item) for item in data["items"]} != {"functions": functions, "classes": classes}:
                raise ValueError(data)
        if "query_validate" in args and "leadingWildcard" not in data["explanation"]["patterns"][0]["warnings"]:
            raise ValueError(data)
        if options.get("dryRun"):
            if data["plan"]["kinds"] != ["class", "function"] or "evidence" in data:
                raise ValueError(data)
            return
        if not operation:
            return
        evidence = data["evidence"]
        if operation == "repository_map":
            summary = evidence["inventory"]
            if "." in args:
                if not {"navigation/start.cpp", "src/worker.py"}.issubset(data["scanned"]["files"]):
                    raise ValueError(data)
            elif summary["files"] != 3 or summary["frequentlyReferenced"][0]["path"] != "navigation/cache.h":
                raise ValueError(data)
        elif operation == "dependencies":
            site, = evidence["imports"]
            if (site["source"] != "navigation/jobs.cpp" or site["destination"] != "navigation/cache.h"
                    or site["resolution"] != "resolved" or site["range"]["startRow"] != 0):
                raise ValueError(data)
        elif operation == "node_at":
            node = evidence["node"]
            if (node["type"], node["text"], node["range"]["startRow"]) != ("identifier", "refresh", 1):
                raise ValueError(data)
        elif operation == "references":
            sites = [(r["path"], r["role"]) for r in evidence["references"]]
            expected = [("src/worker.py", "definition")]
            if "scope" in data["plan"]:
                expected.insert(0, ("src/api.py", "call"))
            if sites != expected:
                raise ValueError(data)
        elif operation == "metrics":
            if data["plan"].get("breakdown") and evidence["functions"][0]["breakdown"] != {"base": 1, "decisions": {}}:
                raise ValueError(data)
            expected = {path for path, _ in functions} if "scope" in data["plan"] else {"src/worker.py"}
            if args.count("--scope") == 2:
                expected = {"src/worker.py", "src/task.py"}
            if set(data["scanned"]["files"]) != expected or evidence["totals"]["functions"] != len(expected):
                raise ValueError(data)
            if data["plan"].get("details") and "Worker.refresh" not in {f["qualifiedName"] for f in evidence["functions"]}:
                raise ValueError(data)
            if data["plan"].get("totalsOnly") and set(evidence) != {"totals"}:
                raise ValueError(data)
        elif operation == "source":
            grouped = "items" in data["plan"]
            rows = evidence["results"] if grouped else [evidence]
            names = ["Worker.refresh", "dispatch"] if grouped else ["Worker.refresh"]
            if [r["source"]["qualifiedName"] for r in rows] != names:
                raise ValueError(data)
            for row in rows:
                selected = row["source"]
                bounds = selected["textRange"]
                raw = (project / selected["path"]).read_bytes()
                if (bounds != selected["declarationRange"] or selected["textTruncated"]
                        or selected["text"].encode() != raw[bounds["startByte"]:bounds["endByte"]]):
                    raise ValueError(data)
        elif operation == "outline" and "items" in data["plan"]:
            rows = evidence["results"]
            if ([row["id"] for row in rows] != [item["id"] for item in data["plan"]["items"]]
                    or [[e["qualifiedName"] for e in row["entries"]] for row in rows]
                    != [["Worker", "Worker.refresh"], ["dispatch"]]):
                raise ValueError(data)
            if data["plan"].get("explicitRanges") and not all(
                    "declarationRange" in e and "nameRange" in e for row in rows for e in row["entries"]):
                raise ValueError(data)
        elif operation == "outline":
            expected = ["answer"] if "src/api.py" in args else ["Worker", "Worker.refresh"]
            if [e["qualifiedName"] for e in evidence["entries"]] != expected:
                raise ValueError(data)
        elif operation == "definitions":
            if data["plan"].get("missingDocs") and evidence["items"][0]["matches"][0]["documentation"]["status"] != "missing":
                raise ValueError(data)
            expected = {"class": classes, "function": functions}
            if "method" in args:
                expected = {"method": {("lib/cache.h", "clear")} if "clear" in args else {("src/worker.py", "refresh")}}
            elif "variable" in args:
                expected = {"variable": {("src/worker.py", "platform")}, "import": {("src/worker.py", "sys")}}
            elif "import" in args:
                expected = {"class": classes, "import": {("src/api.py", "Worker"), ("src/worker.py", "sys")}}
            elif "function" in args:
                expected = {"function": functions}
            if {item["kind"]: {(m["path"], m["name"]) for m in item["matches"]}
                    for item in evidence["items"]} != expected:
                raise ValueError(data)
        elif operation == "tests":
            test, = evidence["tests"]
            if test["edgePath"] != [1, 0] or evidence["nodes"][test["node"]]["qualifiedName"] != "test_ui":
                raise ValueError(data)
        elif data["plan"].get("impact"):
            if ([r["hops"] for r in evidence["impact"]] != [0, 1, 2]
                    or evidence.get("changes", []) != [dict(node=0, status="mapped")]*len(data["plan"].get("changes", []))):
                raise ValueError(data)
        elif operation in ("callers", "callees"):
            path = data["plan"]["file"]
            expected = {
                "app/main.cpp": [("app/main.cpp", "main", "run"), ("app/main.cpp", "run", "leaf")],
                "lib/cache.h": [("lib/reset.cpp", "reset", "Cache::clear")],
                "navigation/cache.h": [("navigation/jobs.cpp", "reset", "Cache::clear")],
                "navigation/start.cpp": [("navigation/start.cpp", "main", "reset"),
                                         ("navigation/jobs.cpp", "reset", "Cache::clear")],
                "src/worker.py": [("src/api.py", "answer", "Worker.refresh")],
            }[path]
            nodes = evidence["nodes"]
            edges = [(nodes[e["caller"]]["path"], nodes[e["caller"]]["qualifiedName"],
                      nodes[e["callee"]]["qualifiedName"]) for e in evidence["edges"]]
            if nodes[0]["path"] != path or edges != expected:
                raise ValueError(data)
        else:
            raise ValueError(f"Missing check for {operation}")

    user = root / "docs/user"
    cli = root / "integrations/opencode-v2/.opencode/skills/structural-search/references/cli-call.md"
    for page, expected in [(root / "README.md", (2, 0)), (user / "README.md", (3, 0)),
                           (user / "tools.md", (33, 12)), (cli, (18, 0))]:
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
            args = [str(project) if w in ("$project_root", "/project") else w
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
