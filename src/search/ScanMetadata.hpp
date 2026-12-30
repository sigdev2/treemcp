#ifndef TREEMCP_SCANMETADATA_HPP
#define TREEMCP_SCANMETADATA_HPP

#include "Workspace.hpp"

#include <QJsonArray>
#include <QJsonObject>

namespace treemcp {

// Metadata clipping never stops the scan or invalidates its evidence.
class ScanMetadata {
public:
    int filesRead = 0;
    int treeBuilds = 0;
    bool incomplete = false;

    void parsed(const QString& path, bool syntaxErrors);
    void report(const QString& path, const QString& message, ScanFailure failure = ScanFailure::File);
    void analysis(const QString& path, const QString& issue, bool affectsScan = true);
    void clip(const QString& limit);
    ScanDiagnostic reporter();
    QJsonObject finish(QJsonObject data) const;
    QJsonObject finishSelection(QJsonObject selection) const;

private:
    QJsonArray files, diagnostics, limits, outputLimits;
    qsizetype fileBytes = 32 * 1024;
    qsizetype diagnosticBytes = 16 * 1024;
    bool filesTruncated = false;
    bool diagnosticsTruncated = false;
    bool hasSyntaxErrors = false;

    QJsonObject summary() const;
    void diagnose(const QString& path, const QString& message);
};

} // namespace treemcp
#endif // TREEMCP_SCANMETADATA_HPP
