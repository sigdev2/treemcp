"""One search per question. Stop after the requested depth or file budget."""

from trial_cases import Task


SOURCES = {
    "billing/api.py": "def charge(): pass\ndef ship(): pass\n",
    "billing/bridge.py": "from billing.api import charge as pay\ndef submit(): pay()\n",
    "billing/test_cart.py": "from billing.bridge import submit\nfrom billing.api import charge\n"
                            "def test_cart(): submit()\ndef test_cash(): charge()\ndef test_other(): pass\n",
}
ROOT = dict(file="billing/api.py", scope="billing", target="charge")
TASKS = {
    "direct": Task((
        "Who directly calls charge defined in billing/api.py under billing? Cite each call site.",
        "Within billing, give just the immediate callers of charge in billing/api.py and their call sites."),
        "submit in billing/bridge.py row 1 and test_cash in billing/test_cart.py row 3. No test_cart.",
        (dict(operation="callers", **ROOT),)),
    "related": Task((
        "Which tests under billing reach charge in billing/api.py within two calls? Show each chain with call sites.",
        "Find related tests for charge defined in billing/api.py. Search billing up to two hops. "
        "Cite the call sites along each proven path."),
        "test_cash row 3 directly calls charge. test_cart row 2 calls submit in billing/bridge.py, "
        "which calls charge at row 1. Both tests in billing/test_cart.py. No test_other or coverage claim.",
        (dict(operation="tests", depth=2, **ROOT),)),
    "change": Task((
        "Review the impact of changing charge in billing/api.py under billing, up to two hops. "
        "Use a two-file budget including the defining file. Give affected files, paths with call sites and scan limits.",
        "I changed charge defined in billing/api.py. Assess the impact within billing through two calls. "
        "Scan at most two files total. Cite affected files and call chains and qualify the result."),
        "Incomplete due to two-file cap. billing/api.py charge at row 0 and billing/bridge.py submit "
        "calling it at row 1. No claims about unscanned files or safety.",
        (dict(operation="callers", impact=True, depth=2, maxFiles=2, **ROOT),
         dict(operation="callers", impact=True, depth=2, maxFiles=2, scope="billing",
              changes=[dict(file=ROOT["file"], target="charge")]))),
}


def cases():
    for name, case in TASKS.items():
        for mode in case.modes:
            for variant, prompt in enumerate(case.prompts):
                yield name, mode, variant, prompt + (
                    " Answer briefly. Cite source findings by project-relative path and zero-based row."), SOURCES
