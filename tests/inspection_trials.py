"""One narrow request per inspection question, including a second wording from a nested directory."""

from trial_cases import Task


FILE = "prices.py"
SOURCES = {
    FILE: 'def charge(n):\n    """Calculate a fee."""\n    return n + 1\n\n'
          'def bill(n):\n    return charge(n)\n\nsaved = charge\n# charge\nlabel = "charge"\n\n'
          'def choose(xs):\n    for x in xs:\n        if x:\n            return x\n    return None\n',
    "stores.py": "class Warm:\n    def get_key(self): pass\nclass Cold:\n"
                 "    def set_key(self): pass\n    def get_key(self): pass\n",
}
FILTER = dict(operation="definitions", file="stores.py", owner="Cold", prefix="get")
MISSING = dict(operation="definitions", file=FILE, kinds="function", missingDocs=True)
TASKS = {
    "filtered": Task((
        "In stores.py find only the methods declared directly on Cold whose names begin with get.",
        "Which methods in stores.py have the prefix get and belong to Cold itself?"),
        "Only Cold.get_key in stores.py row 4.",
        tuple(dict(FILTER, kinds=k, **opts) for k in ("method", "function") for opts in ({}, {"details": True}))),
    "occurrences": Task((
        "In prices.py locate every identifier occurrence of charge including its definition. Give each syntax role.",
        "Find all uses of the spelling charge in prices.py, including declarations and non-call uses. Label their roles."),
        "prices.py row 0 definition, row 5 call, row 7 value. No string or comment.",
        (dict(operation="references", file=FILE, name="charge"),)),
    "incoming": Task((
        "Who directly calls charge within prices.py? Give confirmed call sites only.",
        "In prices.py which functions actually invoke charge directly? Only include confirmed calls."),
        "Only bill calls charge in prices.py row 5.",
        (dict(operation="callers", file=FILE, scope=FILE, target="charge"),)),
    "complex": Task((
        "Review only functions in prices.py with complexity at least 3. Give each score and its breakdown by decision kind.",
        "In prices.py show functions scoring 3 or higher for complexity. Explain each score with decision counts by kind."),
        "Only choose at prices.py row 11. Complexity 3 = base 1 + one for + one if.",
        (dict(operation="metrics", file=FILE, minComplexity=3, breakdown=True),)),
    "undocumented": Task((
        "Which functions in prices.py are missing documentation?",
        "List just the undocumented functions in prices.py."),
        "Only bill at prices.py row 4 and choose at row 11.",
        (MISSING, dict(MISSING, details=True), dict(operation="outline", file=FILE, missingDocs=True))),
}


def cases():
    for name, case in TASKS.items():
        for mode in case.modes:
            for variant, prompt in enumerate(case.prompts):
                yield name, mode, variant, prompt + (
                    " Answer briefly. Cite findings by project-relative path and zero-based row."), SOURCES
