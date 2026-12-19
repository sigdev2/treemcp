"""Independent stage 11 questions. Freeze both wordings and evidence before changing the skill."""

# Each row gives the two declarations, signature headers and their zero-based rows.
# One direct call from run to leaf on the run row. Both functions have complexity one.
LANGUAGES = {
    "ruby": ("rb", "def leaf(); 7; end\ndef run(); leaf(); end\n", "def leaf()", "def run()", 0),
    "kotlin": ("kt", "fun leaf() = 7\nfun run() = leaf()\n", "fun leaf()", "fun run()", 0),
    "swift": ("swift", "func leaf() -> Int { 7 }\nfunc run() -> Int { leaf() }\n",
              "func leaf() -> Int", "func run() -> Int", 0),
    "php": ("php", "<?php\nfunction leaf() { return 7; }\nfunction run() { return leaf(); }\n",
            "function leaf()", "function run()", 1),
    "haskell": ("hs", "leaf x = x\nrun x = leaf x\n", "leaf x", "run x", 0),
    "zig": ("zig", "pub fn leaf() u8 { return 7; }\npub fn run() u8 { return leaf(); }\n",
            "pub fn leaf() u8", "pub fn run() u8", 0),
    "csharp": ("cs", "class Box {\n public static int leaf() { return 7; }\n"
               " public static int run() { return leaf(); }\n}\n", "public static int leaf()", "public static int run()", 1),
}


def cases():
    for language, (ext, source, leaf, run, row) in LANGUAGES.items():
        api, flow, counts, names = [f"{folder}/demo.{ext}" for folder in ("api", "flow", "counts", "catalog")]
        sources = {path: source for path in (api, flow, counts, names)}
        label = "C#" if language == "csharp" else language.title()
        prompts = (
            f"Four independent {label} checks. Where in the catalog directory is the function named exactly leaf "
            f"defined (including methods)? Give all function signatures in {api}. Who directly calls leaf in {flow}, "
            f"within that file only? Give the complexity of each function in {counts}.",
            f"Review {label}. Locate definitions of the exact function name leaf including methods under directory "
            f"catalog. Summarize the function API of {api} with signatures. In {flow} alone, identify direct callers "
            f"of leaf. Report each function's complexity for {counts}.")
        expected = (
            dict(operation="definitions", scope="catalog", language=language, kinds="function", name="leaf"),
            dict(operation="outline", file=api),
            dict(operation="callers", file=flow, scope=flow, target="leaf"),
            dict(operation="metrics", file=counts, details=True))
        answer = (f"{names} leaf at row {row}. {api} {leaf} at {row}, {run} at {row+1}. "
                  f"{flow} only run calls leaf at {row+1}. {counts} leaf at {row} and run at {row+1} both 1.")
        for index, prompt in enumerate(prompts):
            yield language, index, sources, prompt + (
                " Cite paths and zero-based rows. Be brief. If unsupported, state the limitation and stop."), expected, answer
