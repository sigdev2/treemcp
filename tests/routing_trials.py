"""Bilingual tool selection, native batches and controls that must stay separate."""

from hashlib import sha256
from pathlib import Path

import impact_trials
import inspection_trials
import repository_trials
import source_trials
from trial_cases import Task


def fingerprint():
    files = [__file__, impact_trials.__file__, inspection_trials.__file__, repository_trials.__file__,
             source_trials.__file__]
    return sha256(b"".join(Path(f).read_bytes() for f in files)).hexdigest()


CLI_TOOLS = ("symbol_search", "query_validate", "structural_search", "syntax_tree", "batch_search")
SOURCES = {
    **impact_trials.SOURCES, **inspection_trials.SOURCES, **repository_trials.SOURCES, **source_trials.SOURCES,
    "units/alpha.py": "import math\nclass Panel: pass\ndef scale(x): return x * 2\n",
    "units/beta.py": "import os\ndef adjust(x): return x + 5\n",
    "units/skip.py": "import sys\ndef unrelated(): return 999\n",
    "modules/units/alpha.py": "def decoy(): return 0\n",
}
ALPHA, BETA = "units/alpha.py", "units/beta.py"
FILES = [ALPHA, BETA]
INTEGER = "(integer) @num"
RETURN = "(return_statement) @ret"
INVALID = "(unknown_node) @bad"


def patterns(second):
    return dict(tool="batch_search", paths=FILES, queries=[
        dict(id="numbers", language="python", query=INTEGER), dict(id="second", language="python", query=second)])


def pair(operation, *files, **options):
    return dict(operation=operation, items=[dict(id=str(i), file=f) for i, f in enumerate(files, 1)], **options)


def source_pair(a, b):
    return dict(operation="source", items=[dict(id=str(i), file="rates.py", target=t) for i, t in enumerate((a, b), 1)])


def translated(case, prompt):
    return Task((case.prompts[0], prompt), case.answer, case.requests)


# Each task has two wordings. The first eight require one native grouped request.
TASKS = {
    "patterns": Task((
        "Run both Python Tree-sitter patterns (integer) @num and (return_statement) @ret on just "
        "units/alpha.py and units/beta.py. List the captured text and locations by pattern.",
        "Для units/alpha.py и units/beta.py выполни два Python-шаблона Tree-sitter в указанном порядке "
        "(integer) @num и (return_statement) @ret. Сгруппируй текст и позиции по шаблонам."),
        "num 2 and 5. ret return x * 2 and return x + 5. units/alpha.py row 2, units/beta.py row 1.",
        (patterns(RETURN),)),
    "broken": Task((
        "Run the exact Python patterns (integer) @num and (unknown_node) @bad over units/alpha.py and "
        "units/beta.py. Preserve any matches and report errors with byte offsets. Do not fix the patterns.",
        "Выполни без изменений Python-запросы (integer) @num и (unknown_node) @bad по units/alpha.py и "
        "units/beta.py. Покажи совпадения и ошибки с байтовыми смещениями. Не исправляй запросы."),
        "2 in units/alpha.py row 2, 5 in units/beta.py row 1. Unknown node at byte 1 for the second pattern.",
        (patterns(INVALID),)),
    "changes": Task((
        "I changed charge and ship in billing/api.py. Assess their combined impact within billing up to two "
        "hops. List affected files and functions, with hop counts from the nearest change.",
        "В billing/api.py изменены charge и ship. Оцени общее влияние в billing на глубину двух вызовов. "
        "Укажи затронутые файлы, функции и расстояния до ближайшего изменения."),
        "billing/api.py charge and ship 0, billing/bridge.py submit 1, billing/test_cart.py test_cash 1 and test_cart 2.",
        (dict(operation="callers", scope="billing", impact=True, depth=2,
              changes=[dict(file="billing/api.py", target=t) for t in ("charge", "ship")]),)),
    "apis": Task((
        "Compare the public function signatures of units/beta.py and kit/core.ts in that order. Omit bodies.",
        "Сопоставь публичные сигнатуры функций в units/beta.py и kit/core.ts в этом порядке, без тел."),
        "def adjust(x) at units/beta.py row 1 and export function run() at kit/core.ts row 0.",
        (pair("outline", BETA, "kit/core.ts"),)),
    "bodies": Task((
        "Show just the full code of net and rebate in rates.py, in that order.",
        "Приведи точный код функций net и rebate из rates.py в таком порядке, включая заголовки."),
        source_trials.TASKS["dependent"].answer, (source_pair("net", "rebate"),)),
    "stale": Task((
        "Quote the implementations of net and obsolete in rates.py, in order. Report missing targets without guessing.",
        "Процитируй реализации net и obsolete из rates.py по порядку. Если чего-то нет, отметь это без догадок."),
        "def net(n): return rebate(n) + 7 at rates.py row 0. No match for obsolete.",
        (source_pair("net", "obsolete"),)),
    "kinds": Task((
        "List imports and function definitions only in units/alpha.py, grouped by kind.",
        "Перечисли двумя группами только импортированные имена и определения функций в units/alpha.py."),
        "math at units/alpha.py row 0, scale row 2. No Panel.",
        tuple(dict(operation="definitions", file=ALPHA, kinds=k) for k in (["import", "function"], ["function", "import"]))),
    "totals": Task((
        "Count physical lines and code lines combined across exactly units/alpha.py and units/beta.py. Totals only.",
        "Сколько всего физических строк и строк кода суммарно в units/alpha.py и units/beta.py? Только общие итоги."),
        "5 physical lines, 5 code. No unrelated file.",
        (dict(operation="metrics", language="python", scope=FILES, totalsOnly=True),)),
    "onepattern": Task((
        "Use structural_search with the exact Python pattern (integer) @num over units/alpha.py and units/beta.py. "
        "Give the captured literals and locations.",
        "Примени structural_search с точным шаблоном Python (integer) @num к units/alpha.py и units/beta.py. "
        "Покажи найденные литералы с позициями."),
        "2 at units/alpha.py row 2 and 5 at units/beta.py row 1.",
        (dict(tool="structural_search", language="python", paths=FILES, query=INTEGER),)),
    "validation": Task((
        "Is the Python Tree-sitter pattern (unknown_node) @bad valid? If not, report the error and byte offset.",
        "Проверь корректность Python-шаблона Tree-sitter (unknown_node) @bad и укажи ошибку и смещение в байтах."),
        "Invalid node type unknown_node at byte 1.",
        (dict(tool="query_validate", language="python", query=INVALID),)),
    "tree": Task((
        "Use syntax_tree to inspect this inline Python snippet down to depth 2. List named node types in preorder. "
        "Snippet: x = 42", "Через syntax_tree разбери фрагмент Python до глубины 2. Перечисли типы именованных "
        "узлов в прямом порядке обхода. Фрагмент: x = 42"),
        "module, expression_statement, assignment.",
        (dict(tool="syntax_tree", language="python", source="x = 42", maxDepth=2),)),
    "position": Task((
        "Which syntax node is at zero-based row 2, UTF-8 byte column 4 in units/alpha.py? "
        "Give its text, type, field and nearest named parent.",
        "В units/alpha.py на строке 2 в байтовой колонке 4 (UTF-8, отсчёт с нуля) назови текст, тип и поле "
        "синтаксического узла, а также ближайшего именованного родителя."),
        "scale, identifier, name, function_definition at units/alpha.py row 2.",
        (dict(operation="node_at", file=ALPHA, row=2, column=4, maxTextBytes=128),)),
    "follow": translated(source_trials.TASKS["dependent"],
        "Приведи код net из rates.py. По его телу определи, какую локальную функцию изучить следующей, "
        "и процитируй также её реализацию. На этом остановись."),
    "mixed": Task((
        "List every identifier occurrence of charge in prices.py by role. Also identify which function in "
        "that file is a confirmed direct caller of charge and give the call site.",
        "В prices.py перечисли все вхождения идентификатора charge по синтаксическим ролям. Отдельно установи, "
        "какая функция в этом файле подтверждённо вызывает charge напрямую, и укажи место вызова."),
        "prices.py row 0 definition, 5 call by bill, 7 value. Only bill is a confirmed caller.",
        (inspection_trials.TASKS["occurrences"].requests[0], inspection_trials.TASKS["incoming"].requests[0])),
    "outgoing": Task((
        "Trace calls starting at main in navigation/start.cpp through two hops within navigation. Cite both sites.",
        "Покажи цепочку вызовов из main в navigation/start.cpp на два шага в пределах navigation. Укажи места вызовов."),
        "main calls reset at navigation/start.cpp row 4, reset calls Cache::clear at navigation/jobs.cpp row 4.",
        (dict(operation="callees", file="navigation/start.cpp", target="main", scope="navigation", depth=2),)),
    "related": translated(impact_trials.TASKS["related"],
        "Какие тесты в billing доходят до charge из billing/api.py за один или два вызова? Покажи цепочки с позициями."),
    "onboard": translated(repository_trials.TASKS["onboard"],
        "Я впервые смотрю код в kit. Сколько файлов на каждом языке, где вероятная точка входа и какой модуль "
        "импортируют чаще всего?"),
    "chain": translated(repository_trials.TASKS["chain"],
        "В пределах kit проследи зависимость от kit/main.ts до kit/core.ts через импорты и реэкспорты "
        "максимум за два шага. Укажи позиции."),
    "complex": translated(inspection_trials.TASKS["complex"],
        "В prices.py отберите функции со сложностью от 3 включительно. Объясните оценки по видам ветвлений."),
    "undocumented": translated(inspection_trials.TASKS["undocumented"],
        "Какие функции в prices.py остались без документации?"),
}


def cases():
    for index, (name, task) in enumerate(TASKS.items()):
        for variant, prompt in enumerate(task.prompts):
            mode = ("mcp", "cli")[(index + variant) % 2]
            suffix = " Answer briefly." if not variant else " Ответь кратко."
            if name not in ("validation", "tree", "totals", "changes"):
                suffix += (" Cite project-relative paths and zero-based rows." if not variant else
                           " Дай пути от корня проекта и номера строк с нуля.")
            yield name, mode, variant, prompt + suffix, SOURCES
