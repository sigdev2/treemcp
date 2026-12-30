#ifndef TREEMCP_FILEMETRICS_HPP
#define TREEMCP_FILEMETRICS_HPP

#include "SearchStop.hpp"

#include <QJsonArray>
#include <QJsonObject>
#include <tree_sitter/api.h>

namespace treemcp {
class ScanMetadata;

class FileMetrics {
public:
    FileMetrics(const QJsonObject& options, const SearchStop& observer);
    QString collect(TSNode root, const QByteArray& source, const QString& path);
    // Even after the detail list fills, every file contributes to totals.
    bool finished() const
    {
        return false;
    }
    QJsonObject finish(ScanMetadata& metadata) const;

private:
    struct Counts {
        qint64 totalLines = 0;
        qint64 codeLines = 0;
        qint64 commentLines = 0;
        qint64 declarations = 0;
        qint64 functions = 0;
        qint64 errorNodes = 0;
        qint64 missingNodes = 0;
        int longestFunctionLines = 0;
        int maxComplexity = 0;
        int maxNesting = 0;

        void merge(const Counts& file);
        QJsonObject json() const;
    };

    const QJsonObject plan;
    const SearchStop& stop;
    const int maxEntries;
    const bool perFile;
    const bool breakdown;
    const int minComplexity;
    const int minLines;
    const int minNesting;
    Counts totals;
    QJsonArray files;
    QJsonArray functions;
    qsizetype fileBytes = 64 * 1024;
    qsizetype functionBytes = 96 * 1024;
    bool filesFull = false;
    bool functionsFull = false;
};

} // namespace treemcp
#endif // TREEMCP_FILEMETRICS_HPP
