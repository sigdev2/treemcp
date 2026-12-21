#ifndef TREEMCP_DEFINITIONQUERIES_HPP
#define TREEMCP_DEFINITIONQUERIES_HPP

#include <QString>

namespace treemcp {
struct CompiledQuery;
struct LanguageDefinition;
struct SearchStop;

namespace DefinitionQueries {
// Only fixed grammar templates can enter the cache. A null result without an
// error or interruption selects the declaration walker. Cursors stay per request.
const CompiledQuery* lookup(
    const LanguageDefinition& language,
    const QString& kind,
    bool details,
    const SearchStop& stop,
    QString& error);
} // namespace DefinitionQueries
} // namespace treemcp

#endif // TREEMCP_DEFINITIONQUERIES_HPP
