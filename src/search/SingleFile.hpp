#ifndef TREEMCP_SINGLEFILE_HPP
#define TREEMCP_SINGLEFILE_HPP

#include <QJsonObject>
#include <tree_sitter/api.h>
#include <variant>

namespace treemcp {
struct Workspace;
struct SearchStop;
class Scheduler;
class FileJobs;
} // namespace treemcp

namespace treemcp::SingleFile {

// Allow three copies (structured, text and escaping) plus the envelope and ID.
inline constexpr qsizetype ENTRY_BUDGET = 240 * 1024;

// Keep UTF-8 code points and CRLF pairs intact when taking a bounded source prefix.
TSRange prefixRange(const TSRange& range, QByteArrayView bytes, int limit);
bool appendEntry(QJsonArray& entries, const QJsonObject& entry, qsizetype& remaining);

using Result = std::variant<QJsonObject, QString>;

// Arguments have been validated against the descriptor and optional defaults applied.
Result
    run(const QString& name,
        const QJsonObject& arguments,
        const Workspace& workspace,
        const SearchStop& stop,
        Scheduler& scheduler,
        FileJobs* files);

} // namespace treemcp::SingleFile

#endif // TREEMCP_SINGLEFILE_HPP
