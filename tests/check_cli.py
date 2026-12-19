"""Compare one-shot tool calls with MCP and verify the CLI process contract."""

import base64
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from check_workspace import captures, wire_session, write


def check_worker_default(executable):
    def check_one():
        output = subprocess.run([executable, "--help"], capture_output=True, timeout=5, check=True).stderr
        assert b"shared search workers (1 to 8, default 1)" in b" ".join(output.split()), output
        subprocess.run([executable, "--workers", "2", "call", "languages"], capture_output=True, timeout=5, check=True)

    # Child processes inherit the test process's CPU affinity.
    if os.name == "nt":
        import ctypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        handle = ctypes.c_void_p(-1)
        mask, system = ctypes.c_size_t(), ctypes.c_size_t()
        assert kernel.GetProcessAffinityMask(handle, ctypes.byref(mask), ctypes.byref(system))
        if mask.value:
            assert kernel.SetProcessAffinityMask(handle, ctypes.c_size_t(mask.value & -mask.value))
            try:
                check_one()
            finally:
                assert kernel.SetProcessAffinityMask(handle, mask)
    elif hasattr(os, "sched_getaffinity"):
        cpus = os.sched_getaffinity(0)
        os.sched_setaffinity(0, {min(cpus)})
        try:
            check_one()
        finally:
            os.sched_setaffinity(0, cpus)


def check_guide_shell(executable, base):
    guide = (Path(__file__).resolve().parents[1] / "integrations/opencode-v2/.opencode/skills" /
             "structural-search/references/cli-call.md").read_text(encoding="utf-8")
    project = base / "project \u03b2's $root"
    cwd = project / "modules"
    write(project, "src/worker.py", "def editor_marker(): pass\n")
    write(cwd, "src/worker.py", "def cwd_marker(): pass\n")
    binary = base / "tool \u03b2's $bin" / executable.name
    binary.parent.mkdir()
    env = dict(os.environ, TREEMCP_EXECUTABLE=str(binary), TREEMCP_PROJECT_ROOT=str(project))
    if os.name == "nt":
        shutil.copy2(executable, binary)
        env["PATH"] = str(executable.parent) + os.pathsep + env["PATH"]
        script = re.search(r"```powershell\n(.*?)\n```", guide, re.S)[1]
        powershell = Path(os.environ["SYSTEMROOT"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        script = "$ProgressPreference = 'SilentlyContinue'\n" + script + "\nexit $LASTEXITCODE"
        encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
        command = [powershell, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded]
    else:
        binary.symlink_to(executable)
        script = re.search(r"```sh\n(.*?)\n```", guide, re.S)[1]
        command = ["bash", "-eu", "-c", script]
    result = subprocess.run(command, cwd=cwd, env=env, capture_output=True, timeout=10, check=True)
    assert not result.stderr and captures(json.loads(result.stdout)) == [("src/worker.py", "editor_marker")], result
    if os.name != "nt":
        skill = (Path(__file__).resolve().parents[1] / "integrations/opencode-v2/.opencode/skills" /
                 "structural-search/SKILL.md").read_text(encoding="utf-8")
        script = re.search(r"```sh\n(.*?)\n```", skill, re.S)[1]
        write(project, "team's $sources/lib.py", "def literal(): pass\n")
        result = subprocess.run(["bash", "-eu", "-c", script], cwd=cwd, env=env,
                                capture_output=True, check=True, timeout=10)
        hit, = json.loads(result.stdout)["evidence"]["items"][0]["matches"]
        assert not result.stderr and (hit["path"], hit["name"]) == ("team's $sources/lib.py", "literal")


def check_input_schema(spec):
    """Keep shipped input descriptors within the subset enforced by validateArguments."""
    if "anyOf" in spec:
        single, multiple = spec["anyOf"]
        assert single["type"] == "string" and multiple["type"] == "array" and single == multiple["items"]
        check_input_schema(single)
        check_input_schema(multiple)
        return
    kind = spec["type"]
    keys = set(spec) - {"type", "description"}
    if kind == "object":
        assert keys <= {"properties", "required", "additionalProperties", "oneOf", "dependentRequired", "not"}, spec
        assert spec["additionalProperties"] is False
        properties = spec["properties"]
        assert set(spec.get("required", [])) <= properties.keys()
        assert "oneOf" not in spec or spec["oneOf"]
        for option in spec.get("oneOf", []):
            assert set(option) == {"required"} and option["required"] and set(option["required"]) <= properties.keys()
        for key, needed in spec.get("dependentRequired", {}).items():
            assert key in properties and set(needed) <= properties.keys()
        if "not" in spec:
            assert spec["not"] == {"required": ["source", "workspaceId"]}, spec
        for field in properties.values():
            assert "anyOf" in field or field["type"] in {"array", "string", "integer", "boolean"}
            check_input_schema(field)
    elif kind == "boolean":
        assert not keys
    elif kind == "array":
        assert keys <= {"minItems", "maxItems", "items"} and 0 <= spec.get("minItems", 0) <= spec["maxItems"]
        assert all(type(spec[key]) is int for key in keys - {"items"})
        assert spec["items"]["type"] in {"object", "string"}
        check_input_schema(spec["items"])
    elif kind == "integer":
        assert keys <= {"minimum", "maximum", "default"}
        assert 0 <= spec["minimum"] <= spec.get("default", spec["minimum"]) <= spec["maximum"] <= 2**31 - 1
        assert all(type(spec[key]) is int for key in keys)
    elif kind == "string" and "enum" in spec:
        assert keys <= {"enum", "default"} and isinstance(spec["enum"], list) and spec["enum"]
        assert all(isinstance(v, str) for v in spec["enum"])
        assert spec.get("default", spec["enum"][0]) in spec["enum"]
    else:
        assert kind == "string" and keys == {"minLength", "maxLength", "x-maxUtf8Bytes"}
        assert all(type(spec[key]) is int for key in keys)
        assert spec["minLength"] in (0, 1) and spec["maxLength"] == spec["x-maxUtf8Bytes"] >= spec["minLength"]


def check(executable, root, workers):
    example = "src/café.py"
    write(root, example, "def café():\n    return 1\n\nclass Worker:\n    pass\n")
    write(root, "src/hidden.py", "def ignored(): pass\n")
    write(root, ".gitignore", "hidden.py\n")
    write(root, "generated/other.py", "def generated(): pass\n")
    options = ("--ignore-dir", "generated", "--workers", str(workers))
    command = [executable, "--workspace-root", root, *options]

    def invoke(tool, *arguments, data=b"", exit_code=0, message=None):
        run = subprocess.run([*command, "call", tool, *arguments], input=data,
                             cwd=root.parent, capture_output=True, timeout=10)
        assert run.returncode == exit_code, run
        if exit_code:
            assert run.stdout == b"" and message in run.stderr, run
            return None
        assert run.stderr == b"" and run.stdout.endswith(b"\n"), run
        assert run.stdout.count(b"\n") == 1, run
        return json.loads(run.stdout.decode("utf-8"))

    function = "(function_definition name: (identifier) @name)"
    language = {"language": "python"}
    single = {**language, "path": example, "query": function}
    scoped = {**language, "paths": ["."], "query": function}
    batch = {"paths": ["."], "queries": [
        {"id": "functions", **language, "query": function},
        {"id": "classes", **language, "query": "(class_definition name: (identifier) @name)"},
    ]}
    with wire_session(executable, root, *options) as (_, _, request):
        for tool in request("tools/list", {})["tools"]:
            check_input_schema(tool["inputSchema"])

        def mcp(name, **args):
            return request("tools/call", {"name": name, "arguments": args})["structuredContent"]

        for name, args in (
            ("languages", {}),
            ("query_validate", {**language, "query": function}),
            ("symbol_search", {"file": example, "operation": "outline"}),
            ("symbol_search", {"file": example, "operation": "callees", "target": "caf\u00e9", "scope": "."}),
            ("syntax_tree", {**language, "path": example, "maxDepth": 2}),
            ("structural_search", {**language, "source": "def inline(): pass\n", "query": function}),
            ("structural_search", single),
            ("structural_search", scoped),
            ("batch_search", batch),
        ):
            encoded = json.dumps(args, ensure_ascii=False)
            expected = mcp(name, projectRoot=str(root), **args) if name == "symbol_search" else mcp(name, **args)
            assert invoke(name, "--args", encoded) == expected
            assert invoke(name, "--args", "-", data=json.dumps(args, indent=2, ensure_ascii=False).encode()) == expected
        assert captures(invoke("structural_search", "--args", json.dumps(scoped))) == [(example, "café")]
        invalid = {**language, "query": "(missing_node)"}
        validation = invoke("query_validate", "--args", json.dumps(invalid))
        assert validation == mcp("query_validate", **invalid) and not validation["valid"]
        partial = {"paths": ["src"], "queries": [
            {"id": "names", **language, "query": "(identifier) @name", "maxMatches": 1},
            {"id": "invalid", **invalid},
        ]}
        result = invoke("batch_search", "--args", json.dumps(partial))
        assert result == mcp("batch_search", **partial)
        assert result["truncated"] and result["incomplete"] and result["items"][1]["error"]

    # Keep stdin open until exit. The catalog exceeds a Windows pipe buffer,
    # so capture stdout in a file while testing that no stdin read is needed.
    with tempfile.TemporaryFile() as output, subprocess.Popen(
            [executable, "call", "languages"], cwd=root, stdin=subprocess.PIPE,
            stdout=output, stderr=subprocess.PIPE) as child:
        assert child.wait(timeout=5) == 0
        output.seek(0)
        assert json.load(output)["languages"] and not child.stderr.read()

    for removed in ("missing_tool", "file_skeleton", "call_graph"):
        invoke(removed, exit_code=2, message=b"Unknown tool")
    invoke("languages", "--dry-run", exit_code=2, message=b"Use --dry-run with search OPERATION.")
    invoke("symbol_search", "--file", example, exit_code=2, message=b"Use --file with search OPERATION.")
    invoke("check_workspace", exit_code=2, message=b"only available over MCP")
    invoke("release_workspace", "--args", '{"workspaceId":"mcp-id"}', exit_code=2, message=b"only available over MCP")
    invoke("structural_search", "--args", json.dumps(dict(scoped, workspaceId="mcp-id")),
           exit_code=1, message=b"only available over MCP")
    for mode, diagnosis in (("multi-project", b"only available over MCP"), ("mult-project", b"Expected --workspace-mode")):
        rejected = subprocess.run([*command, "--workspace-mode", mode, "call", "languages"],
                                  capture_output=True, timeout=5)
        assert rejected.returncode == 2 and diagnosis in rejected.stderr, rejected
    rejected = subprocess.run([*command, "--workspace-mode", "multi-project", "search", "outline", "--file", "a.py"],
                              capture_output=True, timeout=5)
    assert rejected.returncode == 2 and b"Use --workspace-root for search." in rejected.stderr, rejected
    help_text = subprocess.run([executable, "--help"], capture_output=True, timeout=5, check=True).stderr
    assert b"--workspace-mode" in help_text and b"multi-project" in help_text, help_text
    normalized = b" ".join(help_text.split())
    assert b"Optional for repository_map and dependencies" in normalized, help_text
    assert b"required for scope alone and ambiguous files" in normalized, help_text
    assert b"--direction" in normalized and b"--destination" in normalized, help_text
    invoke("syntax_tree", "--args", json.dumps({**language, "path": "../outside.py"}),
           exit_code=1, message=b"Expected a relative workspace path")
    invoke("structural_search", "--args", json.dumps({**single, "query": "(missing_node)"}),
           exit_code=1, message=b"Unknown node type")
    for malformed in (b"", b"[]", b'{} {}', b'{"x":1,"x":2}', b'{"x":"\xff"}', b'{}\x1aextra'):
        invoke("languages", "--args", "-", data=malformed, exit_code=2, message=b"UTF-8 JSON object")
    invoke("languages", "--args", "-", data=b" " * (1024 * 1024 + 1),
           exit_code=2, message=b"1 MiB")
    invoke("languages", "--args", "-", data=b"{}" + b" " * (1024 * 1024 - 2))
    invoke("languages", "--args", "-", data=b"\xef\xbb\xbf{}\r\n")

    if os.name == "posix":
        malformed = b'{"language":"python","source":"# \xff","query":"(comment) @comment"}'
        invoke("structural_search", "--args", "-", data=malformed, exit_code=2, message=b"UTF-8 JSON object")
        for flags in (("--args", malformed), (b"--args=" + malformed,)):
            invoke("structural_search", *flags, exit_code=2, message=b"UTF-8 command-line arguments")

        reader, writer = os.pipe()
        os.close(reader)
        with os.fdopen(writer, "wb") as stdout:
            run = subprocess.run([*command, "call", "languages"], cwd=root.parent,
                                 stdout=stdout, stderr=subprocess.PIPE, timeout=10)
        assert run.returncode == 1 and b"Cannot write tool result to stdout" in run.stderr, run


def check_ignore_options(executable, root):
    defaults = {"docs", "cmake", "build", "target", "venv", "node_modules", "CMakeFiles", "dist", "coverage",
                "__pycache__"}
    folders = defaults | {"vendor", "third_party", "generated", "biblioth\u00e8que", "vendor,third_party",
                          "\ufeffdocs", "\ufffd"}
    directory_files = {name: {f"{name}/a.py", f"src/{name}/a.py"} for name in folders}
    always_visible = {"src/a.py", "other/Docs/a.py", "sample.py"}
    for path in set().union(always_visible, *directory_files.values()):
        write(root, path, "found\n")

    add, remove, replace, disable = "--add-ignore-dir", "--remove-ignore-dir", "--ignore-dir", "--no-default-ignore"
    cases = [
        ([], defaults),
        ([replace, "vendor"], {"vendor"}),
        ([replace, "vendor", replace, "third_party"], {"vendor", "third_party"}),
        ([add, "vendor"], defaults | {"vendor"}),
        ([add, "vendor", add, "third_party"], defaults | {"vendor", "third_party"}),
        ([remove, "docs", remove, "cmake"], defaults - {"docs", "cmake"}),
        ([remove, "unknown"], defaults),
        ([add, "docs", add, "docs"], defaults),
        ([remove, "Docs"], defaults),
        ([remove, "docs", remove, "docs"], defaults - {"docs"}),
        ([add, "vendor", remove, "vendor"], defaults),
        ([remove, "vendor", add, "vendor"], defaults),
        ([replace, "vendor", add, "generated", remove, "vendor"], {"generated"}),
        ([remove, "vendor", add, "generated", replace, "vendor"], {"generated"}),
        ([replace, "docs", remove, "docs"], set()),
        ([disable], set()),
        ([disable, disable], set()),
        ([disable, add, "vendor"], {"vendor"}),
        ([disable, replace, "vendor"], {"vendor"}),
        ([replace, "vendor", disable], {"vendor"}),
        ([disable, remove, "docs"], set()),
        ([remove, "\ufeffdocs"], defaults),
        ([replace, "\ufeffdocs"], {"\ufeffdocs"}),
        ([replace + "=\ufeffdocs"], {"\ufeffdocs"}),
        ([add, "\ufeffdocs", add, "\ufffd"], defaults | {"\ufeffdocs", "\ufffd"}),
        ([remove, "vendor", add, "vendor", replace, "vendor", disable], set()),
        ([add, "sample.py", add, "biblioth\u00e8que", add, "vendor,third_party"],
         defaults | {"biblioth\u00e8que", "vendor,third_party"}),
    ]
    query = {"language": "python", "query": "(identifier) @name"}
    command = [executable, "--workspace-root", root]

    def invoke(options, tool, args):
        run = subprocess.run([*command, *options, "call", tool, "--args", json.dumps(args)],
                             capture_output=True, timeout=10)
        assert run.returncode == 0 and not run.stderr, run
        return json.loads(run.stdout)

    def check_matches(result, expected, options):
        assert not result["truncated"] and not result["incomplete"], (options, result)
        assert captures(result) == expected, (options, captures(result), expected)

    batch_cases = [[], [add, "vendor"], [remove, "docs", remove, "cmake"],
                   [replace, "vendor", add, "generated", remove, "vendor"], [disable]]
    for options, excluded in cases:
        expected = sorted((path, "found") for path in set().union(
            always_visible, *(directory_files[name] for name in folders - excluded)))
        result = invoke(options, "structural_search", dict(query, paths=["."]))
        assert not result["diagnostics"], (options, result)
        check_matches(result, expected, options)
        if options in batch_cases:
            batch = invoke(options, "batch_search", {"paths": ["."], "queries": [dict(query, id="names")]})
            assert not batch["diagnostics"] and not batch["incomplete"] and not batch["truncated"], (options, batch)
            assert batch["stats"]["filesVisited"] == len(expected), (options, batch)
            item, = batch["items"]
            check_matches(item, expected, options)

    invalid = ["", ".", "..", "a/b", r"a\b", str(root.resolve()), "*", "a\x1fb", "NUL"]
    for option in (replace, add, remove):
        for value in invalid:
            run = subprocess.run([*command, option, value], input=b"", capture_output=True, timeout=5)
            assert run.returncode == 2 and not run.stdout and option.encode() in run.stderr, run
        if os.name == "posix":
            for flags in ([option, b"\xff"], [option.encode() + b"=\xc3"],
                          [replace, add, option.encode() + b"=\xff"]):
                for mode in ([], ["call", "languages"]):
                    run = subprocess.run([*command, *flags, *mode], input=b"", capture_output=True, timeout=5)
                    assert run.returncode == 2 and not run.stdout and option.encode() in run.stderr, run
    run = subprocess.run([*command, add, "a/b", remove, "a/b"], capture_output=True, timeout=5)
    assert run.returncode == 2 and not run.stdout and add.encode() in run.stderr, run


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        executable = Path(sys.argv[1]).resolve()
        check_worker_default(executable)
        check_guide_shell(executable, Path(temp))
        for workers in (1, 8):
            root = Path(temp) / f"workspace with spaces {workers}"
            check(executable, root, workers)
        check_ignore_options(executable, Path(temp) / "ignore options")
