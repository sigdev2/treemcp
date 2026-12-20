#ifndef TREEMCP_DECLARATIONSELECTOR_HPP
#define TREEMCP_DECLARATIONSELECTOR_HPP

#include <QHash>
#include <QJsonArray>
#include <QJsonObject>
#include <span>
#include <tree_sitter/api.h>

namespace treemcp {
struct SearchStop;

// Collect eligible candidates from a single file before applying any display limit.
// The caller owns the candidate IDs and keeps the same source and tree through resolve().
class DeclarationSelector {
public:
    static QString normalize(QJsonObject& args);
    static bool matchesSignature(const QString& text, const QString& signature);
    static QJsonObject candidate(const QString& qualified, const QString& signature, const TSRange& range);
    DeclarationSelector(const QJsonObject& options, const QString& separator);
    void consider(qsizetype id, const QString& qualified, const TSRange& declaration);
    static void resolve(
        std::span<DeclarationSelector> selections,
        TSNode root,
        const QByteArray& source,
        QJsonObject options,
        const SearchStop& stop);
    QJsonObject result(bool full, bool incomplete, qsizetype& selectedId) const;

private:
    struct Candidate {
        qsizetype id;
        QString qualified;
    };
    const QString separator;
    const QString target;
    const QString signature;
    const int start;
    QHash<uint32_t, Candidate> offsets;
    bool collision = false;
    bool needsHeaders = false;
    bool signatureClipped = false;
    bool clipped = false;
    bool failed = false;
    QJsonArray candidates;
    qsizetype selected = -1;
    int matches = 0;
};
} // namespace treemcp

#endif // TREEMCP_DECLARATIONSELECTOR_HPP
