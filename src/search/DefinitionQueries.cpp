#include "DefinitionQueries.hpp"

#include "GrammarRules.hpp"
#include "LanguageRegistry.hpp"
#include "Query.hpp"

#include <map>
#include <mutex>

namespace treemcp::DefinitionQueries {
namespace {

// Each query captures one spelling. Other kinds share the streaming
// declaration extractor so scopes and headers agree with outline and calls.
QString pattern(const QString& language, const QString& kind, bool details)
{
    if (GrammarRules::handles(language)) {
        return {};
    }
    if (language == "python") {
        if (kind == "type") {
            return "(type_alias_statement left: (type (identifier) @name))";
        }
        if (kind == "variable") {
            return "(assignment left: (identifier) @name)";
        }
        if (kind == "import") {
            return "(import_statement name: (dotted_name) @name) "
                   "(import_from_statement name: (dotted_name) @name) "
                   "(future_import_statement name: (dotted_name) @name) "
                   "(aliased_import alias: (identifier) @name)";
        }
        if (!details && kind == "function") {
            return "(function_definition name: (identifier) @name)";
        }
        if (!details && kind == "class") {
            return "(class_definition name: (identifier) @name)";
        }
    } else if (kind == "import") {
        if (language == "cpp" || language == "c") {
            return "(preproc_include path: (_) @name)";
        }
        if (language == "go") {
            return "(import_spec path: (_) @name)";
        }
        if (language == "rust") {
            return "(use_declaration argument: (_) @name)";
        }
        if (language == "java") {
            return "(import_declaration [(identifier) (scoped_identifier)] @name)";
        }
        return "(import_statement source: (string) @name)";
    } else if (kind == "variable") {
        if (language == "go") {
            // Only the first const name has a field in this grammar. Values
            // are nested in expression_list, outside the direct children.
            return "(var_spec name: (identifier) @name) (const_spec (identifier) @name) "
                   "(short_var_declaration left: (expression_list (identifier) @name))";
        }
        if (language == "rust") {
            return "(let_declaration pattern: (identifier) @name) (const_item name: (identifier) @name) "
                   "(static_item name: (identifier) @name)";
        }
        if (language != "cpp" && language != "c") {
            return "(variable_declarator name: (identifier) @name)";
        }
    }
    return {};
}

} // namespace

// The key space is limited to the bundled grammars and fixed strings from
// pattern(). No client query, filter, capture or cursor enters this table.
const CompiledQuery* lookup(
    const LanguageDefinition& language,
    const QString& kind,
    bool details,
    const SearchStop& stop,
    QString& error)
{
    const auto source = pattern(language.id, kind, details);
    if (source.isEmpty() || stop.requested()) {
        return nullptr;
    }
    const auto* grammar = language.language;
    static std::mutex mutex;
    static std::map<const TSLanguage*, std::map<QString, CompiledQuery>> templates;
    {
        std::lock_guard lock(mutex);
        const auto& queries = templates[grammar];
        const auto found = queries.find(source);
        if (found != queries.end()) {
            return &found->second;
        }
    }

    // Compile outside the lock. Concurrent first users may race to publish
    // the same immutable query. Map insertions preserve existing addresses.
    CompiledQuery query;
    const auto result = query.compile(grammar, source, stop);
    if (const auto* diagnostic = std::get_if<QueryDiagnostic>(&result)) {
        error = diagnostic->message;
        return nullptr;
    }
    if (std::get<QueryStatus>(result) == QueryStatus::Interrupted) {
        return nullptr;
    }
    std::lock_guard lock(mutex);
    return &templates[grammar].try_emplace(source, std::move(query)).first->second;
}

} // namespace treemcp::DefinitionQueries
