"""Generate a CycloneDX 1.5 sidecar from one finished reference archive."""

import hashlib
import json
from pathlib import Path, PurePosixPath
import sys
import tarfile
import zipfile


def sha(data):
    return hashlib.sha256(data).hexdigest()


def contents(archive):
    if archive.name.endswith(".zip"):
        with zipfile.ZipFile(archive) as bundle:
            for member in bundle.infolist():
                if not member.is_dir():
                    yield member.filename, bundle.read(member), None
    else:
        with tarfile.open(archive, "r:gz") as bundle:
            for member in bundle:
                if member.isdir():
                    continue
                if member.issym():
                    if PurePosixPath(member.linkname).name != member.linkname:
                        raise ValueError(f"Unexpected library link {member.linkname}")
                elif not member.isfile():
                    raise ValueError(f"Unexpected archive entry {member.name}")
                yield member.name, bundle.extractfile(member).read(), member.linkname or None


def properties(fields):
    return [{"name": f"treemcp:{key}", "value": value} for key, value in fields]


def inventory(archive, destination, docdir, version):
    root = archive.name.removesuffix(".zip").removesuffix(".tar.gz")
    files, components = {}, []
    vendor = f"{docdir}/third_party"
    native = {}
    for entry, data, link in contents(archive):
        path = PurePosixPath(entry).relative_to(root).as_posix()
        if path in files or ".." in PurePosixPath(path).parts:
            raise ValueError(f"Invalid archive path {entry}")
        files[path] = sha(data)
        component = {"type": "file", "bom-ref": path, "name": path,
                     "hashes": [{"alg": "SHA-256", "content": files[path]}]}
        if link:
            component["properties"] = properties([("link-target", link)])
        components.append(component)
        if path == f"{docdir}/runtime/libraries.json":
            native = json.loads(data)

    graph = {root: list(files)}
    program, = [path for path, record in native.items() if record["component"] == "treemcp"]
    seen = set()
    for path, record in native.items():
        if files[path] != record["sha256"]:
            raise ValueError(f"Native file changed after dependency audit: {path}")
        for notice in record["notices"]:
            if notice not in files:
                raise ValueError(f"Missing notice {notice}")
        component = next(c for c in components if c["bom-ref"] == path)
        component["properties"] = properties(
            [("provider", record["component"]), ("provider-version", record.get("version", version))]
            + [("notice", n) for n in record["notices"]] + [("host-import", n) for n in record["host"]])
        if "provider" in record:
            component["externalReferences"] = [{"type": "distribution", "url": record["provider"]}]
        if "purl" in record:
            component["purl"] = record["purl"]
        graph[path] = []
        for dep in record.get("embedded", []):
            ref = f"{path}#{dep['name']}"
            components.append({
                "type": "library", "bom-ref": ref, "name": dep["name"], "version": dep["version"],
                "purl": dep["purl"], "externalReferences": [{"type": "vcs", "url": dep["provider"]}],
                "properties": properties([("embedded-in", path), ("qt-component", dep["source"])] +
                                         [("patch", p) for p in dep.get("patches", [])] +
                                         [("notice", n) for n in record["notices"]])})
            graph[path].append(ref)
        for name in record["imports"]:
            if name not in record["host"]:
                target, = [p for p in files if p.startswith(("bin/", "lib/")) and
                           PurePosixPath(p).name.lower() == name.lower()]
                graph[path].append(target)
        seen.add(path)
    for file in components:
        if file["type"] != "file":
            continue
        path = file["bom-ref"]
        if path.startswith(("bin/", "lib/")) and path not in seen:
            alias, = file["properties"]
            target = str(PurePosixPath(path).with_name(alias["value"]))
            if target not in native or files[path] != files[target]:
                raise ValueError(f"Unaccounted native file {path}")
            graph[path] = [target]

    sources = Path(__file__).resolve().parents[1] / "third_party"
    pinned = {name: checksum for checksum, name in
              (line.split("  ", 1) for line in (sources / "SHA256SUMS").read_text().splitlines())}
    lock = (sources / "dependencies.lock.json").read_bytes()
    if sha(lock) != pinned["dependencies.lock.json"]:
        raise ValueError("Dependency lock differs from vendored checksum")
    for dep in json.loads(lock)["dependencies"]:
        name = dep["name"]
        notice = f"{vendor}/{name}/LICENSE"
        notices = [notice]
        if name == "tree-sitter":
            notices.append(f"{vendor}/tree-sitter/unicode/LICENSE")
        for n in notices:
            source = n.removeprefix(vendor + "/").replace("tree-sitter/unicode/", "tree-sitter/lib/src/unicode/")
            if files[n] != pinned[source]:
                raise ValueError(f"Vendored notice mismatch {n}")
        component = {"type": "library", "bom-ref": name, "name": name, "version": dep["version"],
                     "purl": "pkg:github/" + dep["repository"].split("github.com/")[1].lower() + "@" + dep["commit"],
                     "licenses": [{"license": {"id": dep["license"]}}],
                     "externalReferences": [{"type": "vcs", "url": dep["repository"] + "/tree/" + dep["commit"]}],
                     "properties": properties([("notice", n) for n in notices] +
                                              [("local-change", f"{p}: {v}") for p, v in dep.get("localChanges", {}).items()] +
                                              [("vendored-directory", d) for d in dep["vendoredDirectories"]])}
        components.append(component)
        graph[program].append(name)
    bom = {"bomFormat": "CycloneDX", "specVersion": "1.5", "version": 1,
           "metadata": {"component": {"type": "application", "bom-ref": root, "name": archive.name,
                                      "version": version, "hashes": [{"alg": "SHA-256", "content": sha(archive.read_bytes())}]}},
           "components": components, "dependencies": [{"ref": k, "dependsOn": v} for k, v in graph.items()]}
    destination.mkdir(parents=True, exist_ok=True)
    sidecar = destination / (archive.name + ".cdx.json")
    sidecar.write_text(json.dumps(bom, indent=2) + "\n", encoding="utf-8")
    print(f"{sidecar.name}: {len(files)} archive entries, {len(native)} native files")


if __name__ == "__main__":
    inventory(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], sys.argv[4])
