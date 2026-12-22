#ifndef TREEMCP_MATCHES_HPP
#define TREEMCP_MATCHES_HPP

#include "Query.hpp"

#include <QJsonObject>

#include <functional>
#include <vector>

namespace treemcp {

// Install before starting any workers or using Tree-sitter.
void installParseBudget();
struct ParsedTree {
    Tree tree;
    QString error;
};
ParsedTree parseTree(const QByteArray& source, const TSLanguage* language, const SearchStop& stop);

struct MatchCapture {
    QByteArrayView name;
    uint32_t start;
    uint32_t end;
    TSPoint startPoint;
    TSPoint endPoint;
    QByteArray text;
};

struct SearchMatch {
    QString path;
    QByteArray pathBytes;
    uint16_t pattern;
    bool capturesTruncated;
    std::vector<MatchCapture> captures;

    QJsonObject json() const;
    qsizetype captureNameBytes() const;
    bool clipped() const;
};

// Capture names refer to the compiled query. All source-derived data is copied and bounded.
SearchMatch copyMatch(
    const TSQueryMatch& match,
    const TSQuery* query,
    QByteArrayView source,
    const QString& path,
    const QByteArray& pathBytes);
TSRange sourceRange(TSNode node);
QJsonObject nodeRange(const TSRange& span);
QJsonObject nodeRange(TSNode node);
QString visitMatches(
    TSNode root,
    QByteArrayView source,
    const CompiledQuery& compiled,
    const std::function<bool(const TSQueryMatch&, bool cursorIncomplete)>& visit,
    bool& incomplete,
    const SearchStop& stop,
    Cursor* reusable = nullptr);

} // namespace treemcp
#endif // TREEMCP_MATCHES_HPP
