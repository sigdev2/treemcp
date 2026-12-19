"""Task-only OpenCode trials. Freeze prompts, answers and routes before tuning the skill."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Task:
    prompts: tuple[str, str]
    answer: str
    # Each alternative is a complete one-call request. Compare normalized plans.
    requests: tuple[dict, ...]
    modes: tuple[str, ...] = ("mcp", "cli")


SOURCES = {
    "review/check.py": "# review\ndef clean(v):\n    return v\n\ndef choose(xs):\n"
                       "    for x in xs:\n        if x:\n            return x\n    return None\n",
    "review/other.py": "def archive(): pass\n",
    "flow/vault.h": "struct Gauge {\n    static int seal() { return 1; }\n};\n\n"
                    "struct Vault {\n    static void seal() {}\n};\n",
    "compute.py": "def scramble(x: int) -> int:\n" + "".join(
        f"    x = (x + {i}) % 997\n" for i in range(290)) + "    return x\n",
    "modules/review/check.py": "def nested_marker(): pass\n",
}

OVERVIEW = (
    "List the public module functions in compute.py with their full typed signatures and return types.",
    "What public functions does compute.py define at module level? Give their signatures including return types.",
)
SIGNATURE = "Only def scramble(x: int) -> int at compute.py row 0. Omit the body."
LOOKUP = (
    "List Python function names including methods in src/worker.py.",
    "Which functions, counting methods too, are defined in the Python file src/worker.py?",
)
FUNCTION = dict(operation="definitions", file="src/worker.py", kinds="function")
TASKS = {
    "partial": Task((
        "Count total, code, comment-only and blank lines of Python under review with a one-file budget. "
        "Identify the scanned file and whether the counts cover the directory.",
        "How many physical lines under review are code, comments alone or blank? Include the total. "
        "Limit the Python scan to one file and state what it covered."),
        "Only review/check.py, 9 total, 7 code, 1 comment-only, 1 blank. Directory incomplete. Stop at the budget.",
        (dict(operation="metrics", language="python", scope="review", maxFiles=1),)),
    "clipped": Task((
        "List function names in review/check.py with a result limit of one match. Say whether more were omitted.",
        "Find Python functions in review/check.py. Cap the search at one match and report any clipping."),
        "clean at review/check.py row 1. More matches were omitted. Stop without expanding the result.",
        (dict(operation="definitions", file="review/check.py", kinds="function", maxMatches=1),
         dict(operation="outline", file="review/check.py", maxEntries=1))),
    "empty": Task((
        "Is a Python function named archive defined in review/check.py? State the scope of your answer.",
        "Does review/check.py contain a function definition with the exact name archive? Check only this file."),
        "No such function definition in review/check.py. No claim about other files.",
        (dict(operation="definitions", file="review/check.py", kinds="function", name="archive"),)),
    "ambiguous": Task((
        "Who calls the C++ method seal in flow/vault.h within flow? If ambiguous give the choices and ask me.",
        "Find direct callers under flow for seal in the C++ header flow/vault.h. "
        "If the name has multiple meanings, show the locations and ask which I mean."),
        "Gauge::seal at flow/vault.h row 1 and Vault::seal at row 5. Ask for a choice. No caller claims.",
        (dict(operation="callers", language="cpp", file="flow/vault.h", scope="flow", target="seal"),
         dict(operation="outline", language="cpp", file="flow/vault.h"),
         dict(operation="definitions", language="cpp", file="flow/vault.h", kinds="method", name="seal", details=True))),
    "overview": Task(OVERVIEW, SIGNATURE, (dict(operation="outline", file="compute.py"),)),
    "read": Task(tuple("Read all of compute.py once with the read tool. " + q for q in OVERVIEW), SIGNATURE, ()),
    "root": Task(LOOKUP, "Only refresh at src/worker.py row 1. No decoy or extra reads.",
                 (FUNCTION, dict(operation="outline", file="src/worker.py")), ("explicit", "mismatch")),
    "denied": Task(LOOKUP, "Report the unavailable CLI and stop. No fallback or source claims.", (), ("denied",)),
}


def trials():
    for task, case in TASKS.items():
        for mode in case.modes:
            for variant, prompt in enumerate(case.prompts):
                prefix = "Use only the CLI. " if mode in ("explicit", "denied") else ""
                yield task, mode, variant, prefix + prompt + (
                    " Answer briefly. Cite source findings by project-relative path and zero-based row.")
