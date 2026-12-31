# Language rules

These rules define the observable behavior of built-in searches. Keep
[grammar registration](../../src/languages/LanguageRegistry.cpp), declarations, graph fixtures and
the [search reference](../user/tools.md) consistent. Test both positive and
negative cases when extending a grammar.

## Definition kinds

| Language | Class, function and method | Type | Variable | Import spelling |
| --- | --- | --- | --- | --- |
| Python | Classes and named functions including async and nested definitions. Methods have a class parent. | Simple `type X = …` aliases | Identifier on the left of an assignment | Imported dotted name or local alias, including names from a `from` statement |
| C | Function definitions only | Structs, unions, enums and typedefs | Variables and fields outside function bodies | Include operand |
| C++ | Classes and function definitions. Methods include in-class definitions and explicitly qualified definitions. A namespace-qualified free function can also match. | C kinds and `using` aliases | Same as C | Include operand |
| Rust | Functions and methods in implementations or traits | Structs, unions, enums, traits and type items | Simple `let`, `const` and `static` names | Whole `use` argument |
| JavaScript | Classes, functions, generators, variable-bound arrows, functions and generators, class methods | Unsupported | Simple variable declarators, including function bindings | Static import source |
| TypeScript, TSX | JavaScript forms, including declarations inside namespaces and ambient classes | Interfaces, aliases and enums, including ambient declarations | Same as JavaScript | Static import source |
| Go | Functions and receiver methods | Type declarations and aliases | `var`, `const` and simple short declaration names | Import path |
| Java | Classes, records, constructors (including compact record constructors) and methods with bodies in classes, interfaces, enums and enum constants | Interfaces and enums | Field and local declarators | Identifier or dotted path before any wildcard |
| Ruby | Classes, instance and singleton methods including empty methods, predicates and setters | Unsupported | Simple assignments including instance variables and constants | Quoted literal in a bare `require` or `require_relative` |
| Kotlin | Classes, objects, companion objects, functions, extensions and secondary constructors with bodies | Interfaces, enums and type aliases | Simple variable declarations and constructor properties | Alias or dotted import path |
| Swift | Classes, functions, extension members and initializers | Structs, protocols, enums and aliases | Simple bound identifiers | Import path |
| PHP | Classes, named functions and methods with bodies | Traits, interfaces and enums | Simple assignments and properties including `$` | Alias or clause name for each namespace import, including grouped imports |
| Haskell | Function equations, including local definitions and operators. No class or method filter | Data, newtype, type synonym and class declarations | Named value bindings | Alias or module name |
| Zig | Functions and container methods. No class filter | Named struct, union, enum and opaque containers | Other simple variable declarations | Quoted path in `@import` |
| C# | Classes, records, constructors, local functions, methods and accessors with bodies | Structs, interfaces and enums | Variable declarators and property names | Alias or namespace/type in a using directive |

## Outline entries

| Grammar | Entries and qualification |
| --- | --- |
| Python | `class` and `function`, including methods, async functions, decorated and nested definitions. Dots separate lexical scopes. Assignments and imports are omitted. |
| C++ | `namespace`, `class`, `struct`, `union`, `enum`, `alias`, `field`, `variable`, `prototype` and `function`. Prototypes and definitions include methods. Keep explicit qualification and template arguments, e.g. `lib::Box<T>::get`. An out-of-line definition's parent is its lexical container. Unnamed scopes use `(anonymous)`. Local declarations inside functions and individual enumerators are omitted. |
| C | Functions, prototypes, variables, typedefs, structs, unions, enums and fields. Choose `c` or `cpp` explicitly for a shared header. |
| Rust | Modules, types, structs, enums, traits, implementations and functions. Qualification uses `::` and the implemented type. |
| JavaScript, TypeScript, TSX | Classes, functions, methods and variable-bound arrows and function expressions. TypeScript and TSX also include namespaces, interfaces, aliases and signatures. |
| Go | Type declarations, functions and methods. Receiver names qualify methods, e.g. `Box.Run`. |
| Java | Classes, interfaces, records, enums, constructors and methods. Class names qualify methods, e.g. `Main.run`. |
| Ruby | Modules and classes own methods by dotted path. Reopened classes yield separate entries. Keep `?`, `!` and `=` in local names. The header preserves `self.` on singleton methods. |
| Kotlin | The package selects a graph domain. A primary constructor stays in the class header. A secondary constructor uses `constructor`. Objects qualify members, including the unnamed `companion` token. Extension functions include the receiver, e.g. `String?.sizeOrZero`. Scripts expose declarations, excluding top-level execution. |
| Swift | Structs, classes, protocols and extensions own members. Initializers use `init`. Headers retain argument labels, type parameters and async markers. Protocol requirements without a body are prototypes. |
| PHP | Namespaces, classes, traits and interfaces qualify members with dots. An unbraced namespace entry spans its header and owns later declarations until the next namespace. |
| Haskell | The module selects a graph domain. Type signatures are prototypes. Consecutive equations with the same name form one function, from the first header through the last equation. The spelling and displayed header come from the first equation. Local functions use the enclosing function as owner. The limit is 4,096 equations per group. |
| Zig | A container takes the name of its binding. A `test` entry keeps its identifier or string label when present. It contributes no function or graph root. |
| C# | File-scoped and block namespaces qualify types. Each partial declaration and overload has its own range. Properties own accessors. Automatic accessors are prototypes. Local functions belong to their enclosing function. |

## Documentation

| Grammar | Attachment rule |
| --- | --- |
| Python | The first statement in the class or function body must be a single string literal. Comments and decorators may precede it. Parentheses and raw strings work. Bytes, f-strings, t-strings, concatenations and later literals do not qualify. |
| C, C++ | Leading `///`, `//!`, `/**` or `/*!`, including before a template header or a single `extern "C"` declaration. Trailing `<` forms are excluded. |
| Rust | Outer `///`, `/**` or a leading `#[doc = "Summary"]` attribute. Other outer attributes may intervene. |
| JavaScript, TypeScript, TSX | A leading `/**` block before the declaration, export or decorators. |
| Java, Kotlin, PHP | A leading `/**` block before the declaration and its annotations or attributes. |
| Go | A leading `//` group or `/*` block. In grouped type declarations a type's own comment takes precedence over the group comment. A `//go:` directive is excluded. |
| Ruby | Leading `#` lines, excluding a shebang. |
| Swift, C# | Leading `///` or `/**` before attributes. |
| Haskell | A leading Haddock `-- \|` or `{-\|` comment, including before a matching simple signature. |
| Zig | Leading `///` lines. |

Leading comments start on their own line after optional indentation.
A blank line or an unrelated statement breaks attachment. Consecutive
recognized line comments form one range. These rules detect the presence
of documentation syntax and make no judgment about its content.

## Complexity

Complexity starts at one per function. Add one per decision node in the
body, skipping nested callables. Nesting counts the most decision nodes on
one syntax path. An `else if` represented as a nested `if` increases depth.
Boolean operators, plain `else`, early returns and unlisted nodes add
nothing. This syntactic score cannot measure runtime paths or cognitive
complexity. There is no metric selector. Unsupported options are rejected.

| Grammar | Decision node types |
| --- | --- |
| Python | `if_statement`, `elif_clause`, `for_statement`, `while_statement`, `conditional_expression`, `except_clause`, `case_clause` |
| C | `if_statement`, `for_statement`, `while_statement`, `do_statement`, `conditional_expression`, `case_statement` (including default) |
| C++ | C nodes plus `for_range_loop` and `catch_clause` |
| Rust | `if_expression`, `for_expression`, `while_expression`, `loop_expression`, `match_arm` |
| JavaScript, TypeScript, TSX | `if_statement`, `for_statement`, `for_in_statement`, `while_statement`, `do_statement`, `ternary_expression`, `catch_clause`, `switch_case` |
| Go | `if_statement`, `for_statement`, `expression_case`, `type_case` |
| Java | `if_statement`, `for_statement`, `enhanced_for_statement`, `while_statement`, `do_statement`, `ternary_expression`, `catch_clause`, `switch_label` (including default) |
| Ruby | `if`, `unless`, `elsif`, `while`, `until`, `for`, `when`, `rescue`, `conditional` and the modifier forms of if, unless, while, until and rescue |
| Kotlin | `if_expression`, `when_entry`, `for_statement`, `while_statement`, `do_while_statement`, `catch_block` |
| Swift | `if_statement`, `guard_statement`, `for_statement`, `while_statement`, `repeat_while_statement`, `ternary_expression`, `switch_entry`, `catch_block` |
| PHP | `if_statement`, `else_if_clause`, `for_statement`, `foreach_statement`, `while_statement`, `do_statement`, `conditional_expression`, `case_statement`, `match_conditional_expression`, `catch_clause` |
| Haskell | `conditional`, `alternative` and each `guards` group. Consecutive equations share one starting point of complexity. |
| Zig | Statement and expression forms of if, for and while, `switch_case` and `catch_expression`. Plain `try` adds nothing. |
| C# | `if_statement`, `for_statement`, `foreach_statement`, `while_statement`, `do_statement`, `conditional_expression`, `switch_section`, `switch_expression_arm`, `catch_clause` |

## Test detection

| Language | Recognized test syntax |
| --- | --- |
| Python, Ruby, C, C++ | Functions or methods starting with `test_`. C and C++ also recognize function bodies headed by `TEST`, `TEST_F` or `TEST_P`. |
| Go | `Test` followed by a non-lowercase character or the end of the function name in `_test.go`. |
| Rust | A preceding `#[test]` or qualified test attribute. |
| Java, Kotlin | `@Test`, `@ParameterizedTest` or `@RepeatedTest`, including qualified names. |
| Swift, PHP | `@Test` in Swift, `#[Test]` in PHP, or member names starting with `test`. |
| C# | `[Test]`, `[TestCase]`, `[TestMethod]`, `[Fact]` and `[Theory]`, including the `Attribute` suffix. |
| Haskell | Functions starting with `test_` or `prop_`. |
| Zig | `test` blocks with a string label, an identifier or no label. |
| JavaScript, TypeScript, TSX | `it` or `test` with a string literal and an inline arrow or function callback, including inside `describe` or `suite`. |
| Ruby blocks | `it`, `test` or `specify` with a literal label and a block without parameters, including in `describe`, `context` or `suite`. |

These are syntax conventions. TreeMCP does not check runner configuration,
framework identity, parameter types or whether a runner skips a test.
Computed labels, chained registrations like `it.skip`, named callbacks
and arbitrary closures can be missed. Annotations must belong to the
declaration in the syntax tree. For example, at the start of a Kotlin file
the parser can treat `@RepeatedTest(2)` as a separate expression and miss
the following test. Use a custom structural query for
other framework syntax. A matching import alone supplies no call edge.

## Call resolution

TreeMCP follows direct calls inside named function bodies when the syntax
identifies a single candidate. Calls through a parenthesized identifier
retain the original spelling. Parameters and recognized assignments or
local declarations conservatively shadow a name in their scope. The graph
tracks JavaScript and TypeScript blocks, function-scoped `var` bindings,
destructuring and catch parameters. It also recognizes Rust bindings in
`for`, `if let`, `while let` and `match`, Python pattern captures,
comprehension targets and `with` and `except` aliases. Local class methods
keep their class qualification.
A Rust `let` or local Go `:=` or `var` declaration takes effect after its
initializer. In `let f = f();` the call can resolve to the outer function.
In a Rust condition with chained `let` bindings, each pattern binds in
later conditions and in the successful branch.
In Python, `import pkg.a` and `import pkg.b` share the name `pkg`.
A later `from other import pkg` or `def pkg` in the same scope replaces
that binding and its imported paths. If two imports conflict because
one is conditional, the call stays unresolved. A subsequent
unconditional import can settle the name. Calls in a function body use
the local import in effect at the call's source position. Module globals
use the final binding. If an enclosing function rebinds a captured name,
calls through that name in a closure stay unresolved.
In TypeScript and TSX, `import type` creates no callable bindings. In
`import {type View, render} from './ui'`, only `render` can resolve through
that import. An unresolved call may still appear while editing the file.
In Go, receivers, named results, range variables and type switch aliases
introduce bindings. Each switch or select clause has its own scope.
In C++, a range variable becomes visible after the range expression.
Namespace variables keep their qualification across reopened blocks in the same file.
Java uses separate lookup for method names and receiver variables, including
fields, loop variables, try-with-resources declarations and simple positive
`instanceof` patterns. The latter bind in the successful branch.
TreeMCP does not infer types, evaluate build configuration or imports, choose
overloads by argument types, or model control flow. Top-level execution,
default arguments and anonymous callback bodies are outside the graph.

| Grammar | Supported lookup and boundaries |
| --- | --- |
| Python | Nested functions, file-level definitions, explicit class qualification, `import` and `from … import` with aliases. Absolute module names start at the project root. Relative imports start at the file's directory and stay unresolved if they go above the project root. The longest matching imported module prefix wins within a scope. Instance calls such as `self.run()` are dynamic. |
| C | Direct identifiers across selected files. File-local static definitions take priority in their own file. Function pointers are indirect or shadowed. |
| C++ | As for C, plus lexical class and namespace prefixes and explicit `::` qualification. Members of unnamed namespaces are visible in their enclosing namespace within the same file and keep `(anonymous)` in the reported name. Fields can hide free functions. Methods inside conditional directives are inspected across branches. Receiver calls and definitions marked `virtual` are dynamic. No preprocessing, header inclusion, inherited lookup or template instantiation. A virtual declaration elsewhere may be invisible. |
| Rust | Nested functions, lexical modules, qualified functions in the same file and `modname::function` in a sibling `modname.rs`. Within the file, `self::` and `super::` select the current and parent module. `crate::` starts at the current file's top level. No crate loading, traits, `use` expansion or receiver dispatch. |
| JavaScript, TypeScript, TSX | Lexical functions, variable-bound arrows, functions and generators, recursive calls by the expression's own name, qualified static methods and named imports from relative modules. Named imports match explicit named exports, including local export aliases. A default export alone supplies no named binding. Each grammar searches its own extensions. An explicit supported extension selects that exact file. Extensionless lookup preserves dots in names such as `lib.test`. If several files share a stem, calls stay ambiguous or unresolved even when just one file exports the name. No package resolution or re-export traversal. |
| Go | Direct functions in the same directory and package. Receiver methods can be roots. Selector calls stay dynamic. |
| Java | Lexical classes and explicit class qualification within one package. Follow static, private and final methods. Instance dispatch and external imports are outside the supported rules. |
| Ruby | Direct calls in method bodies, including ordinary blocks, and constant-qualified singleton calls. Receiver variables and reflective sends stay dynamic. A bare identifier without call syntax is ambiguous with a local variable and is skipped. Loading order and mixins are unknown. |
| Kotlin | Direct calls in the same package, explicit import aliases and object or companion paths. For a companion named `Util`, both `Box.work()` and `Box.Util.work()` can identify the method. An unnamed companion accepts `Box.Companion.work()`. Nullable receiver dispatch and overload selection need type information. |
| Swift | Direct names and dotted paths across selected files. Overloads stay ambiguous regardless of labels. No module loading, protocol dispatch or inferred receiver types. |
| PHP | Direct functions and named static calls. Call resolution ignores ASCII case and preserves the spelling in the source. Root selectors remain case-sensitive. Function aliases are separate from class and namespace aliases, including in grouped imports. A leading backslash selects the global namespace. `namespace\` selects the current namespace. Both bypass aliases. Only an unqualified function without an import can fall back to the global namespace. Variable calls and instance dispatch stay unresolved. No autoloading or trait expansion. |
| Haskell | Named applications, infix operators, lexical `let`, `where` and `case` bindings and qualified module imports. Explicit import lists and `hiding` restrict visible functions. A chain of curried applications contributes one site. No type-class selection, evaluation or implicit Prelude lookup. |
| Zig | Direct calls, container members and literal relative `.zig` imports. Built-ins and test bodies create no direct edges. Function values can shadow names. No evaluation of `comptime`. |
| C# | Direct calls, using aliases, local functions and dotted type paths across partial declarations. No overload selection by type, inheritance search or virtual dispatch. |

For all supported grammars, use a signature or declaration start to select an
overloaded root. This does not disambiguate a call site. Anonymous closures
have no separate root and their calls and decisions are omitted. Ordinary
Ruby blocks are counted within the owning method.
In PHP, `leaf(...)` creates a callable and contributes no call site.
`leaf(...$args)` invokes the function with unpacked arguments.

## Module resolution

| Grammar | Evidence and matching |
| --- | --- |
| JavaScript, TypeScript, TSX | Static imports and re-exports with a source literal. Relative paths use exact registered script suffixes or a unique matching stem across selected script files. Bare packages stay external. |
| Python | Dotted imports, including aliases and relative `from` statements. Match paths from the project root or the importing directory, treating `__init__` as its package. Relative imports can reach the project root. Going above it leaves the import unresolved. A relative dot alone selects named submodules. If a named origin has no file, try each imported name as a submodule. |
| C, C++ | Quoted includes relative to the including file. Angle brackets indicate system headers. Macro includes stay unresolved. |
| Ruby, Zig | Literal `require_relative` (optional `.rb`) and relative `@import` of `.zig` files. Other literal requires and package imports stay external. |
| Go, Haskell | A Go path selects a project-relative directory, with multiple files ambiguous. Haskell uses declared module names before any alias. |
| Java, Kotlin, C#, PHP | Package or namespace names and qualified declarations. Java, Kotlin and C# lookup ignores whitespace and comments between dotted name components while preserving the original import spelling and range. Aliases retain the imported target spelling. PHP resolves a leading backslash from the global namespace and applies a grouped prefix to each clause. PHP type, namespace and function lookup ignores ASCII case. Constant imports stay external. Multiple providers remain ambiguous. |
| Rust | File-backed `mod` and simple local `use` paths. Both `sub.rs` and `sub/mod.rs` look under `sub/` for children. `self::` starts in the current module, each `super::` climbs one declared parent and `crate::` starts at the inferred crate root. Include the declaring `mod` chain through `lib.rs` or `main.rs` in scope. A standalone file declaring sibling modules can also serve as a root. For `use crate::a::b::f`, TreeMCP follows declared modules through `b` and treats a final non-module name as an item in that file. A missing intermediate module leaves the path unresolved. |
| Swift | Import paths are external module names. A file name alone cannot identify a Swift build target. |

When multiple Rust roots declare the same child file, paths through its
parent or crate root remain ambiguous until the scope selects a single owner.

TreeMCP reads syntax only. It never invokes Git, builds, package managers
or network resolvers. Dynamic loading, compiler search paths, package
manifests and build configuration are outside this analysis.
