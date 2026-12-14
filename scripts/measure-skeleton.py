"""Count raw source and compact file_skeleton payload tokens using a local Gemma GGUF."""

import argparse
import json
from pathlib import Path
import subprocess
import tempfile


def fixtures():
    small = Path(__file__).resolve().parents[1] / "tests/fixtures/opencode/src"
    for language, name in (("python", "worker.py"), ("cpp", "widget.cpp")):
        yield language, name, (small / name).read_text(encoding="utf-8")
    yield "python", "long.py", (
        "def transform(x: int) -> int:\n"
        + "".join(f"    x = (x * 31 + {i}) % 65521\n" for i in range(512))
        + "    return x\n"
    )
    yield "cpp", "long.cpp", (
        "int transform(int x) {\n"
        + "".join(f"    x = (x * 31 + {i}) % 65521;\n" for i in range(512))
        + "    return x;\n}\n"
    )


def tokens(options, path):
    command = [options.tokenizer, "-m", options.model, "--ids", "--no-bos", "--no-escape",
               "--no-parse-special", "--binary-file", path]
    ids = json.loads(subprocess.check_output(command))
    if not isinstance(ids, list) or not ids:
        raise ValueError("Expected a nonempty list of token IDs")
    return len(ids)


def measure(options):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for language, name, source in fixtures():
            path = root / name
            path.write_bytes(source.encode())
            payload = subprocess.check_output(
                [options.program, "--workspace-root", root, "call", "file_skeleton", "--args", "-"],
                input=json.dumps(dict(language=language, path=name)).encode()).removesuffix(b"\n")
            result = json.loads(payload)
            if not result["entries"] or any(result[k] for k in ("incomplete", "truncated", "hasSyntaxErrors")):
                raise ValueError(f"Unexpected outline for {name}")
            output = root / "payload.json"
            output.write_bytes(payload)
            print(json.dumps(dict(file=name, sourceBytes=path.stat().st_size, payloadBytes=len(payload),
                                  sourceTokens=tokens(options, path), payloadTokens=tokens(options, output))))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", type=Path)
    parser.add_argument("model", type=Path)
    parser.add_argument("--tokenizer", default="llama-tokenize")
    measure(parser.parse_args())
