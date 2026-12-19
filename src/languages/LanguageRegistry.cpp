#include "LanguageRegistry.hpp"

#include <tree_sitter/api.h>

extern "C" {
const TSLanguage* tree_sitter_cpp();
const TSLanguage* tree_sitter_python();
const TSLanguage* tree_sitter_c();
const TSLanguage* tree_sitter_rust();
const TSLanguage* tree_sitter_javascript();
const TSLanguage* tree_sitter_typescript();
const TSLanguage* tree_sitter_tsx();
const TSLanguage* tree_sitter_go();
const TSLanguage* tree_sitter_java();
const TSLanguage* tree_sitter_ruby();
const TSLanguage* tree_sitter_kotlin();
const TSLanguage* tree_sitter_swift();
const TSLanguage* tree_sitter_php();
const TSLanguage* tree_sitter_haskell();
const TSLanguage* tree_sitter_zig();
const TSLanguage* tree_sitter_c_sharp();
}

namespace treemcp::LanguageRegistry {

const QList<LanguageDefinition>& getLanguages()
{
    using Op = SearchCatalog::Operation;
    // Capabilities are opt-in. Adding a grammar or operation cannot enable an untested pair.
    constexpr SearchCatalog::Operations navigation { Op::Outline,       Op::Callers,     Op::Callees,
                                                     Op::Definitions,   Op::NodeAt,      Op::Metrics,
                                                     Op::Tests,         Op::Source,      Op::References,
                                                     Op::RepositoryMap, Op::Dependencies };
    static const QStringList classes { "class", "function", "method", "type", "variable", "import" };
    static const QStringList functions { "function", "method", "type", "variable", "import" };
    static const QList<LanguageDefinition> LANGUAGES {
        { QStringLiteral("cpp"),
          { QStringLiteral(".cpp"),
            QStringLiteral(".cc"),
            QStringLiteral(".cxx"),
            QStringLiteral(".C"),
            QStringLiteral(".hpp"),
            QStringLiteral(".hh"),
            QStringLiteral(".hxx"),
            QStringLiteral(".h") },
          tree_sitter_cpp(),
          navigation,
          classes },
        { QStringLiteral("python"),
          { QStringLiteral(".py"), QStringLiteral(".pyi") },
          tree_sitter_python(),
          navigation,
          classes },
        { QStringLiteral("c"),
          { QStringLiteral(".c"), QStringLiteral(".h") },
          tree_sitter_c(),
          navigation,
          { "function", "type", "variable", "import" } },
        { QStringLiteral("rust"), { QStringLiteral(".rs") }, tree_sitter_rust(), navigation, functions },
        { QStringLiteral("javascript"),
          { QStringLiteral(".js"), QStringLiteral(".jsx"), QStringLiteral(".mjs"), QStringLiteral(".cjs") },
          tree_sitter_javascript(),
          navigation,
          { "class", "function", "method", "variable", "import" } },
        { QStringLiteral("typescript"),
          { QStringLiteral(".ts"), QStringLiteral(".mts"), QStringLiteral(".cts") },
          tree_sitter_typescript(),
          navigation,
          classes },
        { QStringLiteral("tsx"), { QStringLiteral(".tsx") }, tree_sitter_tsx(), navigation, classes },
        { QStringLiteral("go"), { QStringLiteral(".go") }, tree_sitter_go(), navigation, functions },
        { QStringLiteral("java"), { QStringLiteral(".java") }, tree_sitter_java(), navigation, classes },
        { QStringLiteral("ruby"),
          { QStringLiteral(".rb") },
          tree_sitter_ruby(),
          navigation,
          { "class", "function", "method", "variable", "import" } },
        { QStringLiteral("kotlin"),
          { QStringLiteral(".kt"), QStringLiteral(".kts") },
          tree_sitter_kotlin(),
          navigation,
          classes },
        { QStringLiteral("swift"), { QStringLiteral(".swift") }, tree_sitter_swift(), navigation, classes },
        { QStringLiteral("php"), { QStringLiteral(".php") }, tree_sitter_php(), navigation, classes },
        { QStringLiteral("haskell"),
          { QStringLiteral(".hs") },
          tree_sitter_haskell(),
          navigation,
          { "function", "type", "variable", "import" } },
        { QStringLiteral("zig"), { QStringLiteral(".zig") }, tree_sitter_zig(), navigation, functions },
        { QStringLiteral("csharp"), { QStringLiteral(".cs") }, tree_sitter_c_sharp(), navigation, classes }
    };
    return LANGUAGES;
}

const LanguageDefinition* getLanguage(const QString& id)
{
    for (const LanguageDefinition& definition : getLanguages()) {
        if (definition.id == id) {
            return &definition;
        }
    }
    return nullptr;
}

} // namespace treemcp::LanguageRegistry
