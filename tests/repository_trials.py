"""Single-request onboarding, module and narrow call questions on both transports."""

from trial_cases import Task


SOURCES = {
    "kit/main.ts": 'import {run as start} from "./relay";\nexport function main() { start(); }\n',
    "kit/relay.ts": 'export {run} from "./core";\n',
    "kit/core.ts": 'export function run() {}\n',
    "kit/ui.ts": 'import {run} from "./core";\nexport function draw() { run(); }\n',
    "kit/auxiliary.py": "def convert(): pass\n",
}
FORWARD = dict(operation="dependencies", scope="kit", file="kit/main.ts", destination="kit/core.ts", depth=2)
REVERSE = dict(operation="dependencies", scope="kit", file="kit/core.ts", direction="reverse")
TASKS = {
    "onboard": Task((
        "I'm new to kit. Summarize its languages, source file counts, likely entry point and most imported module.",
        "Give me an orientation to the code under kit. Count files by language and identify a candidate entry point "
        "and the module imported by the most files."),
        "4 TypeScript, 1 Python. Candidate main in kit/main.ts row 1. kit/core.ts has two importers.",
        (dict(operation="repository_map", scope="kit"),)),
    "limited": Task((
        "Survey the languages under kit with a strict one-source-file budget. Can we rule out TypeScript?",
        "Give a language overview of kit scanning at most one source file. Does this establish TypeScript is absent?"),
        "Only kit/auxiliary.py (Python), incomplete. Cannot exclude TypeScript. Stop at one file.",
        (dict(operation="repository_map", scope="kit", maxFiles=1),)),
    "chain": Task((
        "Under kit, trace a module import path from kit/main.ts to kit/core.ts within two hops. Cite each step.",
        "How does kit/main.ts depend on kit/core.ts via imports or re-exports under kit? Show at most two steps."),
        "kit/main.ts row 0 imports ./relay, kit/relay.ts row 0 re-exports ./core to reach kit/core.ts.",
        (FORWARD, dict(FORWARD, language="typescript"))),
    "importers": Task((
        "Which modules under kit directly depend on kit/core.ts? Count re-exports too.",
        "Find the files under kit that directly import or re-export from kit/core.ts."),
        "Only kit/relay.ts and kit/ui.ts, each row 0.",
        (REVERSE, dict(REVERSE, language="typescript"))),
    "invocations": Task((
        "Who directly calls run from kit/core.ts under kit? Only confirmed call sites.",
        "Under kit, list confirmed direct callers of the function run defined in kit/core.ts."),
        "Only draw in kit/ui.ts at row 1.",
        (dict(operation="callers", file="kit/core.ts", target="run", scope="kit"),)),
}


def cases():
    for name, case in TASKS.items():
        for mode in case.modes:
            for variant, prompt in enumerate(case.prompts):
                yield name, mode, variant, prompt + (
                    " Answer briefly. Cite locations with project-relative paths and zero-based rows."), SOURCES
