#include "ScanMetadata.hpp"

#include "SingleFile.hpp"

namespace treemcp {

void ScanMetadata::parsed(const QString& path, bool syntaxErrors)
{
    ++treeBuilds;
    // Workspace paths cannot contain JSON escapes. Charge each as a
    // compact single-element array, keeping a stable prefix on overflow.
    if (!filesTruncated) {
        fileBytes -= path.toUtf8().size() + 4;
        filesTruncated = fileBytes < 0;
        if (!filesTruncated) {
            files.append(path);
        }
    }
    if (syntaxErrors) {
        hasSyntaxErrors = true;
        report(path, QStringLiteral("Syntax errors in source"));
    }
}

void ScanMetadata::diagnose(const QString& path, const QString& message)
{
    if (diagnostics.size() >= 16 ||
        !SingleFile::appendEntry(diagnostics, { { "path", path }, { "message", message } }, diagnosticBytes))
    {
        diagnosticsTruncated = true;
    }
}

void ScanMetadata::report(const QString& path, const QString& message, ScanFailure failure)
{
    incomplete = true;
    if (failure == ScanFailure::FileLimit) {
        if (limits.contains("maxFiles")) {
            return;
        }
        limits.append("maxFiles");
    }
    diagnose(path, message);
}

ScanDiagnostic ScanMetadata::reporter()
{
    return [this](const QString& path, const QString& message, ScanFailure failure) { report(path, message, failure); };
}

void ScanMetadata::analysis(const QString& path, const QString& issue, bool affectsScan)
{
    if (issue.isEmpty()) {
        return;
    }
    if (!limits.contains("analysis")) {
        limits.append("analysis");
    }
    incomplete |= affectsScan;
    diagnose(path, issue);
}

void ScanMetadata::clip(const QString& limit)
{
    if (!outputLimits.contains(limit)) {
        outputLimits.append(limit);
    }
}

QJsonObject ScanMetadata::summary() const
{
    return { { "files", files },
             { "filesTruncated", filesTruncated },
             { "filesRead", filesRead },
             { "treeBuilds", treeBuilds } };
}

QJsonObject ScanMetadata::finish(QJsonObject data) const
{
    auto reached = limits;
    const bool metadataClipped = filesTruncated || diagnosticsTruncated;
    if (metadataClipped) {
        reached.append("metadata");
    }
    for (const auto key : outputLimits) {
        reached.append(key);
    }
    data.insert("scope", summary());
    data.insert("diagnostics", diagnostics);
    data.insert("limitsReached", reached);
    data.insert("hasSyntaxErrors", hasSyntaxErrors);
    data.insert("incomplete", incomplete);
    data.insert("truncated", metadataClipped || !outputLimits.isEmpty());
    if (!data.contains("empty")) {
        data.insert("empty", treeBuilds == 0);
    }
    return data;
}

// A failed root selection already has a final status and optional limits.
QJsonObject ScanMetadata::finishSelection(QJsonObject selection) const
{
    selection.insert("scanned", summary());
    selection.insert("hasSyntaxErrors", hasSyntaxErrors);
    if (!diagnostics.isEmpty()) {
        selection.insert("diagnostics", diagnostics);
    }
    if (!limits.isEmpty()) {
        auto reached = limits;
        for (const auto key : selection.value("limitsReached").toArray()) {
            reached.append(key);
        }
        selection.insert("limitsReached", reached);
    }
    return selection;
}

} // namespace treemcp
