#ifndef TREEMCP_CALLGRAPH_HPP
#define TREEMCP_CALLGRAPH_HPP

#include "SingleFile.hpp"

namespace treemcp {
struct LanguageDefinition;
struct FileScope;
struct PreparedGlobs;

SingleFile::Result callGraph(
    const QJsonObject& arguments,
    const Workspace& workspace,
    const FileScope& scope,
    const PreparedGlobs& globs,
    const LanguageDefinition& grammar,
    const SearchStop& stop);

} // namespace treemcp
#endif // TREEMCP_CALLGRAPH_HPP
