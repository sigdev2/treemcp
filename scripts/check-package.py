"""Exercise the shipped example and stdio catalog in an extracted reference package."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import posixpath
import re
import subprocess
import sys
from threading import Timer
from urllib.parse import quote

from check_docs import check_links, project_version
from ubuntu_runtime import check_libstdcxx


CHECKOUT = Path(__file__).resolve().parents[1]
CLI_GUIDE = "references/cli-call.md"
SKILL_REFERENCES = (CLI_GUIDE, "references/requests.md", "references/workflows.md")


def check_contents(doc, windows):
    """Compare the offline guide, integration and notices with the release checkout."""
    integration = "integrations/opencode-v2"
    skill = f"{integration}/.opencode/skills/structural-search"
    expected = {
        "README.md", "LICENSE", "assets/TreeMCP-logo.png",
        "docs/user/README.md", "docs/user/install.md", "docs/user/opencode.md", "docs/user/tools.md",
        f"{integration}/opencode.json", f"{skill}/SKILL.md",
        *(f"{skill}/{ref}" for ref in SKILL_REFERENCES),
        *(f"schemas/{name}.json" for name in ("languages", "query_validate", "syntax_tree", "symbol_search",
                                              "structural_search", "batch_search", "check_workspace", "release_workspace")),
    }
    if not windows:
        expected.add("config/linux-isolated.py")
    repository = f"https://github.com/sigdev2/treemcp/blob/v{project_version(CHECKOUT)}"
    for name in expected:
        content = (CHECKOUT / name).read_bytes()
        if name == "README.md" or name.startswith("docs/user/"):
            for target in ("docs/development", "CONTRIBUTING.md", "SECURITY.md"):
                relative = posixpath.relpath(target, posixpath.dirname(name) or ".")
                content = content.replace(f"]({relative}".encode(), f"]({repository}/{target}".encode())
        if (doc / name).read_bytes() != content:
            raise ValueError(f"Unexpected package contents: {name}")

    vendor = CHECKOUT / "third_party"
    hashes = {line[66:]: line[:64] for line in (vendor / "SHA256SUMS").read_text().splitlines()}
    lock = json.loads((vendor / "dependencies.lock.json").read_bytes())
    notices = [dep["name"] + "/LICENSE" for dep in lock["dependencies"]]
    for notice in notices + ["tree-sitter/unicode/LICENSE"]:
        source = notice.replace("tree-sitter/unicode/", "tree-sitter/lib/src/unicode/")
        name = f"third_party/{notice}"
        if sha256((doc / name).read_bytes()).hexdigest() != hashes[source]:
            raise ValueError(f"Incorrect notice for {notice}")
        expected.add(name)

    # Audited CPack archives include native notices beyond a plain cmake --install.
    inventory = doc / "runtime/libraries.json"
    if inventory.exists():
        expected.add("runtime/libraries.json")
        for library in json.loads(inventory.read_bytes()).values():
            for notice in library["notices"]:
                expected.add(notice.removeprefix("share/doc/treemcp/"))
    actual = {p.relative_to(doc).as_posix() for p in doc.rglob("*") if not p.is_dir() or p.is_symlink()}
    if actual != expected:
        raise ValueError(f"Unexpected files: {sorted(actual - expected)}, missing: {sorted(expected - actual)}")


def check_cpp_runtime(runtime, components, graph):
    # Follow the executable's actual SONAME to the provider in this archive.
    alias = "lib/libstdc++.so.6"
    if alias not in graph["bin/treemcp"]:
        raise ValueError("Missing libstdc++ dependency")
    target, = graph[alias]
    record = runtime[target]
    version = record.get("version")
    check_libstdcxx(version)
    purl = f"pkg:deb/ubuntu/libstdc++6@{quote(version, safe='')}?arch=amd64"
    component = components[target]
    versions = [p["value"] for p in component["properties"] if p["name"] == "treemcp:provider-version"]
    if (record["component"] != "libstdc++6" or record.get("purl") != purl or component.get("purl") != purl
            or versions != [version] or components[alias]["hashes"] != component["hashes"]
            or component["hashes"] != [{"alg": "SHA-256", "content": record["sha256"]}]):
        raise ValueError("Inconsistent libstdc++ provider or inventory")


def dependency_graph(entries, application, components, runtime):
    known = set(components) | {application}
    if application in components:
        raise ValueError("Duplicate application component")
    graph = {}
    for entry in entries:
        ref = entry["ref"]
        targets = entry["dependsOn"]
        if ref in graph or ref not in known or not isinstance(targets, list):
            raise ValueError(f"Invalid dependency entry for {ref}")
        if len(set(targets)) != len(targets) or not known.issuperset(targets):
            raise ValueError(f"Invalid dependency targets for {ref}")
        graph[ref] = targets
    if application not in graph or not graph.keys() >= runtime.keys():
        raise ValueError("Missing application or runtime dependency entry")
    return graph


def file_digest(path):
    digest = sha256()
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


def check_application(application, filename, version, windows):
    package = f"treemcp-{version}-" + ("win64" if windows else "Linux")
    expected = package + (".zip" if windows else ".tar.gz")
    if (filename != expected or application["type"] != "application" or application["name"] != expected
            or application["bom-ref"] != package or application["version"] != version):
        raise ValueError(f"Expected the application record for {expected}")


def check_native_dependencies(graph, runtime, files, vendor, windows):
    # Compare edges with the independent import inventory inside the archive.
    # ELF import names are case sensitive. Windows DLL names are not.
    normalize = str.casefold if windows else str
    native = {p for p in files if p.startswith(("bin/", "lib/"))}
    by_name = {normalize(posixpath.basename(p)): p for p in native}
    program = "bin/treemcp.exe" if windows else "bin/treemcp"
    if (len(by_name) != len(native) or not native.issuperset(runtime)
            or runtime.get(program, {}).get("component") != "treemcp"):
        raise ValueError("Invalid native file inventory")
    for path, record in runtime.items():
        imports = {normalize(name) for name in record["imports"]}
        if imports - by_name.keys() != {normalize(name) for name in record["host"]}:
            raise ValueError(f"Inconsistent host imports for {path}")
        expected = {by_name[name] for name in imports & by_name.keys()}
        expected.update(f"{path}#{entry['name']}" for entry in record.get("embedded", []))
        if path == program:
            expected.update(vendor)
        if set(graph[path]) != expected:
            raise ValueError(f"Inconsistent dependencies for {path}")


def check_inventory(root, archive):
    bom = json.loads(archive.with_name(archive.name + ".cdx.json").read_bytes())
    if (bom["bomFormat"], bom["specVersion"]) != ("CycloneDX", "1.5"):
        raise ValueError("Unexpected inventory format")
    application = bom["metadata"]["component"]
    windows = sys.platform == "win32"
    check_application(application, archive.name, project_version(CHECKOUT), windows)
    if application["hashes"] != [{"alg": "SHA-256", "content": file_digest(archive)}]:
        raise ValueError("Archive digest does not match inventory")
    components = {c["bom-ref"]: c for c in bom["components"]}
    if len(components) != len(bom["components"]):
        raise ValueError("Duplicate component")
    runtime = json.loads((root / "share/doc/treemcp/runtime/libraries.json").read_bytes())
    graph = dependency_graph(bom["dependencies"], application["bom-ref"], components, runtime)
    actual = {p.relative_to(root).as_posix(): file_digest(p)
              for p in root.rglob("*") if p.is_file()}
    files = {key for key, c in components.items() if c["type"] == "file"}
    if files != actual.keys() or files != set(graph[application["bom-ref"]]):
        raise ValueError("Unexpected archive inventory")
    for path, digest in actual.items():
        if components[path]["hashes"] != [{"alg": "SHA-256", "content": digest}]:
            raise ValueError(f"Incorrect SHA-256 for {path}")
    vendor = json.loads((CHECKOUT / "third_party/dependencies.lock.json").read_bytes())["dependencies"]
    check_native_dependencies(graph, runtime, files, {dep["name"] for dep in vendor}, windows)
    for dep in vendor:
        component = components[dep["name"]]
        if (component["type"], component["name"], component["version"]) != ("library", dep["name"], dep["version"]):
            raise ValueError(f"Incorrect vendored component {dep['name']}")
    for path, record in runtime.items():
        if actual[path] != record["sha256"]:
            raise ValueError(f"Incorrect native file digest for {path}")
    for path in files - runtime.keys():
        if not path.startswith(("bin/", "lib/")):
            continue
        link = root / path
        target = link.readlink().as_posix() if link.is_symlink() else ""
        to = posixpath.join(posixpath.dirname(path), target)
        if (not target or to not in runtime or graph.get(path) != [to]
                or components[path].get("properties") != [{"name": "treemcp:link-target", "value": target}]):
            raise ValueError(f"Inconsistent library link for {path}")
    qt = "bin/Qt6Core.dll" if windows else "lib/libQt6Core.so.6.12.1"
    lock = json.loads((CHECKOUT / "packaging/toolchain.json").read_bytes())
    for part in (("windows", "mingw") if windows else ("linux", "icu")):
        for name, digest in lock[part]["runtime"].items():
            if actual[("bin/" if windows else "lib/") + name] != digest:
                raise ValueError(f"Incorrect reference runtime {name}")
    if not windows:
        check_cpp_runtime(runtime, components, graph)
    expected = {f"{qt}#{entry['name']}": entry for entry in runtime[qt]["embedded"]}
    if expected.keys() != {key for key in graph[qt] if components[key]["type"] == "library"}:
        raise ValueError("Embedded Qt components differ from the package inventory")
    for key, entry in expected.items():
        c = components[key]
        props = c["properties"]
        patches = [p["value"] for p in props if p["name"] == "treemcp:patch"]
        if (any(c[field] != entry[field] for field in ("name", "version", "purl"))
                or c["externalReferences"] != [{"type": "vcs", "url": entry["provider"]}]
                or {"name": "treemcp:qt-component", "value": entry["source"]} not in props
                or patches != entry.get("patches", [])):
            raise ValueError(f"Inconsistent embedded Qt component {key}")
    linked = {components[key]["name"]: components[key] for key in graph[qt]}
    for name, version in (("PCRE2", "10.49"), ("pcre2-sljit", "10.49"), ("zlib", "1.4")):
        if name == "zlib" and not windows:
            if name in linked or "lib/libz.so.1" not in graph[qt]:
                raise ValueError("Expected external zlib")
            target, = graph["lib/libz.so.1"]
            if (runtime[target]["component"] != "zlib1g"
                    or not components[target]["purl"].startswith("pkg:deb/ubuntu/zlib1g@")
                    or components[target]["purl"] != runtime[target]["purl"]):
                raise ValueError("Expected an Ubuntu zlib package identifier")
            continue
        c = linked[name]
        if (c["version"] != version or not c["purl"].startswith("pkg:github/") or not c["externalReferences"]
                or (name != "pcre2-sljit" and not any(p["name"] == "treemcp:patch" for p in c["properties"]))):
            raise ValueError(f"Incomplete embedded component {name}")
    print(f"Verified {len(actual)} archive files and Qt Core dependency records")


def check(root, image):
    windows = sys.platform == "win32"
    doc = Path("share/doc/treemcp")
    check_contents(root / doc, windows)
    check_links(root / doc, package_version=project_version(CHECKOUT))
    integration = root / doc / "integrations/opencode-v2"
    skill = integration / ".opencode/skills/structural-search"
    config = json.loads((integration / "opencode.json").read_bytes())["mcp"]["servers"]["treemcp"]
    body = (skill / "SKILL.md").read_text(encoding="utf-8")
    if (any(f"]({ref})" not in body or not (skill / ref).is_file() for ref in SKILL_REFERENCES) or
            "name: structural-search" not in body or "symbol_search" not in body or
            config["command"] != ["{env:TREEMCP_EXECUTABLE}", "--workspace-root", "{env:TREEMCP_PROJECT_ROOT}"] or config["cwd"] != "."):
        raise ValueError("Packaged OpenCode skill or server configuration mismatch")
    example = re.search(r"call structural_search --args - <<'JSON'\n([^\n]+)\nJSON",
                        (skill / CLI_GUIDE).read_text(encoding="utf-8"))
    args = json.loads(example[1])
    prefix = []
    runtime = root
    workspace = CHECKOUT / "tests/fixtures/opencode"
    env = os.environ.copy()
    if image:
        runtime = Path("C:/package" if windows else "/package")
        mounted = runtime.parent / "fixtures"
        prefix = ["docker", "run", "--rm", "-i", "--network", "none",
                  "--volume", f"{root}:{runtime}:ro", "--volume", f"{workspace}:{mounted}:ro",
                  "--workdir", str(runtime)]
        if not windows:
            prefix += ["--env", "LANG=C.UTF-8"]
        workspace = mounted
    else:
        env = {k: v for k, v in env.items() if k.upper() in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "HOME")}
        env["PATH"] = str(Path(env["SYSTEMROOT"]) / "System32") if "SYSTEMROOT" in env else ""
        if not windows:
            env["LANG"] = "C.UTF-8"
    exe = runtime / "bin" / ("treemcp.exe" if windows else "treemcp")
    command = prefix + (["--entrypoint", str(exe), image] if image else [str(exe)])

    def run(*options, data=None):
        result = subprocess.run([*command, *options], input=data, text=True, encoding="utf-8",
                                capture_output=True, cwd=root, env=env, timeout=120)
        if result.returncode:
            raise RuntimeError(f"{options}: exit {result.returncode}\n{result.stderr}\n{result.stdout}")
        return result.stderr if options in (("--help",), ("--version",)) else result.stdout

    run("--self-check")
    version = run("--version").strip().removeprefix("treemcp ")
    if not body.startswith(f'---\nname: structural-search\nversion: "{version}"\n'):
        raise ValueError(f"Packaged skill does not match TreeMCP {version}")
    worker = "src/worker.py"
    # Exercise every advertised operation through both CLI forms, including
    # default expansion. Keep expectations independent of the flag parser.
    cases = {
        "definitions": (dict(file=worker, kinds="function"), ["--file", worker, "--kind", "function"]),
        "outline": (dict(file=worker, documentation=True), ["--file", worker, "--documentation"]),
        "repository_map": (dict(scope="navigation"), ["--scope", "navigation"]),
        "dependencies": (dict(scope="navigation", file="navigation/jobs.cpp", destination="navigation/cache.h"),
                         ["--scope", "navigation", "--file", "navigation/jobs.cpp", "--destination", "navigation/cache.h"]),
        "references": (dict(file=worker, name="refresh"), ["--file", worker, "--name", "refresh"]),
        "source": (dict(file=worker, target="Worker.refresh", kind="method"),
                   ["--file", worker, "--target", "Worker.refresh", "--kind", "method"]),
        "node_at": (dict(file=worker, language="python", row=1, column=8, maxTextBytes=32),
                    ["--file", worker, "--language", "python", "--row", "1", "--column", "8", "--max-text-bytes", "32"]),
        "metrics": (dict(file=worker, breakdown=True), ["--file", worker, "--breakdown"]),
        "callers": (dict(file="navigation/cache.h", target="Cache::clear", scope="navigation"),
                    ["--file", "navigation/cache.h", "--target", "Cache::clear", "--scope", "navigation"]),
        "tests": (dict(file=worker, target="Worker.refresh", scope="src"),
                  ["--file", worker, "--target", "Worker.refresh", "--scope", "src"]),
        "callees": (dict(file=worker, target="Worker.refresh", scope="."),
                    ["--file", worker, "--target", "Worker.refresh", "--scope", "."]),
    }
    results = {}
    frames = [
        {"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25", "capabilities": {},
         "clientInfo": {"name": "package-check", "version": "1"}}},
        {"method": "notifications/initialized"}, {"id": 2, "method": "tools/list", "params": {}},
    ]
    with subprocess.Popen([*command, "--workspace-root", str(workspace)], cwd=root, env=env,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          text=True, encoding="utf-8") as process:
        watchdog = Timer(120, process.kill)
        watchdog.start()
        try:
            def send(frame):
                process.stdin.write(json.dumps({"jsonrpc": "2.0", **frame}) + "\n")
                process.stdin.flush()

            def call(ident, name, arguments):
                send({"id": ident, "method": "tools/call", "params": {"name": name, "arguments": arguments}})
                reply = json.loads(process.stdout.readline())
                if reply.get("id") != ident or reply.get("result", {}).get("isError"):
                    raise ValueError(f"Unexpected packaged {name} response: {reply}")
                return reply["result"]["structuredContent"]

            for frame in frames:
                send(frame)
            init, catalog = (json.loads(process.stdout.readline()) for _ in range(2))
            match = call(3, "check_workspace", {"projectRoot": str(workspace)})
            if not match["matches"] or not match["workspaceId"]:
                raise ValueError(f"Packaged project check failed: {match}")
            miss = call(4, "check_workspace", {"projectRoot": str(workspace.parent)})
            if miss != {"matches": False}:
                raise ValueError(f"Packaged project check matched a different root: {miss}")
            mcp_result = call(5, "structural_search", dict(args, workspaceId=match["workspaceId"]))
            languages = call(6, "languages", {})
            extensions = {"ruby": [".rb"], "kotlin": [".kt", ".kts"], "swift": [".swift"], "php": [".php"],
                          "haskell": [".hs"], "zig": [".zig"], "csharp": [".cs"]}
            actual = {item["id"]: item["extensions"] for item in languages["languages"]}
            if len(actual) != 16 or any(actual.get(key) != value for key, value in extensions.items()):
                raise ValueError("Packaged grammar registry mismatch")
            for index, language in enumerate(extensions):
                request = dict(language=language, query="(_) @item", explain=True)
                result = call(100 + index, "query_validate", request)
                if not result["valid"] or result["explanation"]["captureCount"] != 1:
                    raise ValueError(f"Cannot compile {language} query")
            for index, (operation, (options, flags)) in enumerate(cases.items(), 10):
                if operation == "callees":
                    method = results["outline"]["evidence"]["entries"][1]
                    options["startByte"] = method["range"]["startByte"]
                    flags.extend(["--start-byte", str(options["startByte"])])
                request = dict(options, operation=operation, projectRoot=str(workspace))
                preview = call(2 * index, "symbol_search", dict(request, dryRun=True))
                result = call(2 * index + 1, "symbol_search", request)
                if (preview != dict(plan=result["plan"], status="planned", next="execute", absenceSupported=False)
                        or result["plan"]["operation"] != operation
                        or result["status"] != ("empty" if operation in ("callees", "tests") else "complete")
                        or result["absenceSupported"] != (result["status"] == "empty")):
                    raise ValueError(f"Unexpected packaged plan or status: {preview}, {result}")
                results[operation] = result
            group = dict(operation="outline", items=[dict(id="1", file=worker), dict(id="2", file="src/task.py")],
                         explicitRanges=True)
            totals = dict(operation="metrics", language="python", scope="src", totalsOnly=True)
            change = dict(file="navigation/cache.h", target="Cache::clear", startByte=79)
            impact = dict(operation="callers", scope="navigation", impact=True, changes=[change], depth=2)
            affected = call(52, "symbol_search", dict(impact, projectRoot=str(workspace)))
            if [item["edgePath"] for item in affected["evidence"]["impact"]] != [[], [0], [1, 0]]:
                raise ValueError("Incorrect impact paths")
            grouped = call(50, "symbol_search", dict(group, projectRoot=str(workspace)))
            selections = dict(operation="source", items=[dict(id="a", file=worker, target="refresh"),
                                                         dict(id="b", file=worker, target="Worker", kind="class")])
            bodies = call(53, "symbol_search", dict(selections, projectRoot=str(workspace)))
            if bodies["scanned"]["treeBuilds"] != 1 or bodies["scanned"]["filesRead"] != 1:
                raise ValueError("Packaged source selections did not share work")
            summary = call(51, "symbol_search", dict(totals, projectRoot=str(workspace)))
            explain_args = dict(language="python", query="(_) @item", explain=True)
            explained = call(12, "query_validate", explain_args)
            if call(7, "release_workspace", {"workspaceId": match["workspaceId"]}) != {"released": True}:
                raise ValueError("Packaged workspace release failed")
        finally:
            process.stdin.close()
            status = process.wait(timeout=120)
            watchdog.cancel()
        if status or process.stderr.read() or process.stdout.read():
            raise ValueError("Unexpected output or exit from packaged MCP server")
    expected = {"languages", "syntax_tree", "symbol_search", "query_validate", "structural_search", "batch_search",
                "check_workspace", "release_workspace"}
    names = [tool["name"] for tool in catalog["result"]["tools"]]
    if (init["id"] != 1 or init["result"]["protocolVersion"] != "2025-11-25" or
            init["result"]["serverInfo"]["version"] != version or
            catalog["id"] != 2 or set(names) != expected or len(names) != len(expected)):
        raise ValueError("Unexpected packaged MCP catalog or handshake")
    for name in expected:
        schema = json.loads((root / doc / f"schemas/{name}.json").read_bytes())
        if schema != next(tool for tool in catalog["result"]["tools"] if tool["name"] == name):
            raise ValueError(f"Packaged {name} schema disagrees with tools/list")
    help_search = re.search(r"\[search ([\w|]+)\]", run("--help"))
    if (not help_search or set(help_search[1].split("|")) != cases.keys()
            or json.loads(run("call", "languages")) != languages
            or not languages["languages"] or any(set(lang["operations"]) != cases.keys()
                                                for lang in languages["languages"])):
        raise ValueError("Packaged discovery, help and operation fixtures disagree")
    base = ["--workspace-root", str(workspace)]
    for operation, (options, flags) in cases.items():
        direct = json.loads(run(*base, "search", operation, *flags))
        cli = json.loads(run(*base, "call", "symbol_search", "--args", "-",
                             data=json.dumps(dict(options, operation=operation))))
        if direct != results[operation] or cli != direct:
            raise ValueError(f"Packaged search, call and MCP results differ for {operation}")
    for request, flags, expected in (
        (impact, ["callers", "--scope", "navigation", "--impact", "--change", json.dumps(change), "--depth", "2"], affected),
        (group, ["outline", "--item", worker, "--item", "src/task.py", "--explicit-ranges"], grouped),
        (selections, ["source", "--item", json.dumps(selections["items"][0]),
                      "--item", json.dumps(selections["items"][1])], bodies),
        (totals, ["metrics", "--language", "python", "--scope", "src", "--totals-only"], summary),
    ):
        if (json.loads(run(*base, "search", *flags)) != expected or expected["status"] != "complete"
                or json.loads(run(*base, "call", "symbol_search", "--args", "-", data=json.dumps(request))) != expected):
            raise ValueError(f"Packaged search option mismatch for {request}")
    selected = grouped["evidence"]["results"][0]["entries"][1]
    if (selected["nameRange"] != results["definitions"]["evidence"]["items"][0]["matches"][0]["range"]
            or selected["declarationRange"] != results["outline"]["evidence"]["entries"][1]["range"]
            or set(summary["evidence"]) != {"totals"} or summary["evidence"]["totals"]["functions"] != 2):
        raise ValueError("Incorrect packaged ranges or aggregate counts")
    if results["definitions"]["evidence"]["items"][0]["matches"][0]["name"] != "refresh":
        raise ValueError("Unexpected packaged definition")
    if [e["qualifiedName"] for e in results["outline"]["evidence"]["entries"]] != ["Worker", "Worker.refresh"]:
        raise ValueError("Unexpected packaged skeleton")
    incoming = results["callers"]["evidence"]
    edge, = incoming["edges"]
    if (incoming["nodes"][edge["caller"]]["qualifiedName"] != "reset" or edge["range"]["startRow"] != 4
            or results["callees"]["evidence"]["nodes"][0]["qualifiedName"] != "Worker.refresh"):
        raise ValueError("Unexpected packaged graph")
    if json.loads(run(*base, "call", "query_validate", "--args", "-", data=json.dumps(explain_args))) != explained:
        raise ValueError("Packaged query explanations differ")
    inventory = results["repository_map"]["evidence"]["inventory"]
    route = results["dependencies"]["evidence"]
    if (inventory["files"] != 3 or inventory["entryPoints"][0]["qualifiedName"] != "main"
            or route["edgePath"] != [0] or route["imports"][0]["destination"] != "navigation/cache.h"):
        raise ValueError("Incorrect repository inventory or import path")
    ref, = results["references"]["evidence"]["references"]
    if (ref["role"], ref["enclosing"], ref["range"]["startRow"]) != ("definition", "Worker", 1):
        raise ValueError("Unexpected packaged identifier occurrence")
    body = results["source"]["evidence"]["source"]
    if body["text"].splitlines() != ["def refresh(self):", "        pass"] or body["textTruncated"]:
        raise ValueError("Unexpected packaged declaration source")
    node, metrics = results["node_at"], results["metrics"]
    hit = node["evidence"]["node"]
    if node["status"] != "complete" or (hit["type"], hit["field"], hit["text"]) != ("identifier", "name", "refresh"):
        raise ValueError(f"Unexpected packaged node: {node}")
    function, = metrics["evidence"]["functions"]
    if (metrics["status"] != "complete" or metrics["evidence"]["totals"]["codeLines"] != 3
            or (function["qualifiedName"], function["lines"], function["complexity"]) != ("Worker.refresh", 2, 1)):
        raise ValueError(f"Unexpected packaged metrics: {metrics}")
    pattern, = explained["explanation"]["patterns"]
    if not explained["valid"] or pattern["warnings"] != ["leadingWildcard"] or pattern["captures"][0]["name"] != "item":
        raise ValueError(f"Unexpected packaged query explanation: {explained}")
    result = json.loads(run("--workspace-root", str(workspace), "call", "structural_search", "--args", "-",
                            data=json.dumps(args)))
    match, = result["matches"]
    capture, = match["captures"]
    if (result != mcp_result or match["path"] != "src/worker.py" or capture["text"] != "refresh" or capture["textTruncated"] or
            match["capturesTruncated"] or any(result[k] for k in ("truncated", "incomplete", "hasSyntaxErrors"))):
        raise ValueError(f"Unexpected packaged CLI result: {result}")
    print("Package self-check, MCP catalog, workspace selection, searches, metrics and query explanation passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--image", help="Run the executable inside this native runtime-only Docker image")
    parser.add_argument("--archive", type=Path, help="verify the archive, its CycloneDX inventory and extracted files")
    options = parser.parse_args()
    if options.archive:
        check_inventory(options.root.resolve(), options.archive)
    check(options.root.resolve(), options.image)
