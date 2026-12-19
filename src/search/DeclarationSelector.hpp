#ifndef TREEMCP_DECLARATIONSELECTOR_HPP
#define TREEMCP_DECLARATIONSELECTOR_HPP

#include <QHash>
#include <QJsonObject>
#include <tree_sitter/api.h>

namespace treemcp {
struct SearchStop;

// Collect eligible candidates from a single file before applying any display limit.
// The caller owns the candidate IDs and keeps the same source and tree through finish().
class DeclarationSelector {
public:
    static QString normalize(QJsonObject& args);
    static bool matchesSignature(const QString& text, const QString& signature);
    static QJsonObject candidate(const QString& qualified, const QString& signature, const TSRange& range);
    DeclarationSelector(const QJsonObject& options, const QString& separator);
    void consider(qsizetype id, const QString& qualified, const TSRange& declaration);
    QJsonObject finish(
        TSNode root,
        const QByteArray& source,
        const SearchStop& stop,
        bool full,
        bool incomplete,
        qsizetype& selectedId);

private:
    struct Candidate {
        qsizetype id;
        QString qualified;
    };
    const QJsonObject args;
    const QString separator;
    const QString target;
    const int start;
    QHash<uint32_t, Candidate> offsets;
    bool collision = false;
};
} // namespace treemcp

#endif // TREEMCP_DECLARATIONSELECTOR_HPP
