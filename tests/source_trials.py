"""Read implementations, stopping after the requested declarations. Controls ask for more work."""

from trial_cases import Task


FILE = "rates.py"
SOURCES = {
    FILE: "def net(n):\n    return rebate(n) + 7\n\ndef rebate(n):\n    return n // 4\n\n"
          "def unrelated(x):\n" + "".join(f"    x = (x + {i}) % 997\n" for i in range(280)) + "    return x\n",
    "fees.py": "def tax(n):\n    return 3 * n\n",
}
NET = dict(operation="source", file=FILE, target="net")
TAX = dict(operation="source", file="fees.py", target="tax")
HELPER = dict(operation="source", file=FILE, target="rebate")
PAIR = dict(operation="source", items=[dict(id="1", file=FILE, target="net"),
                                       dict(id="2", file="fees.py", target="tax")])
KNOWN = ("Quote the implementation of net in rates.py, including the def line.",
         "Show just the exact code of the function net from rates.py, header and body.")
BOTH = ("Quote the two implementations of net in rates.py and tax in fees.py in that order.",
        "Show the exact code, header and body, for rates.py's net and fees.py's tax, respectively.")
SINGLE = "rates.py row 0, def net(n): return rebate(n) + 7. No other code."
DOUBLE = "rates.py row 0, def net(n): return rebate(n) + 7. fees.py row 0, def tax(n): return 3 * n."
TASKS = {
    "known": Task(KNOWN, SINGLE, (NET,)),
    "together": Task(BOTH, DOUBLE, (PAIR,)),
    "dependent": Task((
        "Inspect the implementation of net in rates.py. Then, only if it calls a helper, "
        "inspect that helper in the same file. Quote both implementations.",
        "Quote net's implementation in rates.py first. From its body identify which local function "
        "to inspect next and quote its implementation too. Stop after that helper."),
        "net at rates.py row 0 returns rebate(n) + 7. rebate at row 3 returns n // 4. Quote both.",
        (NET, HELPER)),
    "whole": Task(tuple("Read the entire rates.py once with the read tool. " + q for q in KNOWN), SINGLE, ()),
    "separate": Task(tuple("Use two separate searches, one per function in order. " + q for q in BOTH),
                     DOUBLE, (NET, TAX)),
}


def cases():
    for name, case in TASKS.items():
        for mode in case.modes:
            for variant, prompt in enumerate(case.prompts):
                yield name, mode, variant, prompt + (
                    " Answer briefly. Cite source findings by project-relative path and zero-based row."), SOURCES
