#ifndef TREEMCP_WORKSPACE_HPP
#define TREEMCP_WORKSPACE_HPP

#include "WorkspaceNode.hpp"
#include <memory>
#include <QSet>
#include <QStringList>
#include <variant>

namespace treemcp {

struct PreparedGlobs;

enum class WorkspaceMode {
    Project,
    MultiProject
};

inline constexpr qsizetype MAX_FILE_BYTES = 8 * 1024 * 1024;
inline constexpr qsizetype FILE_SIZE_CEILING = 32 * 1024 * 1024;

struct Workspace {
    Workspace(const QString& directory, QSet<QString> exclusions);
    Workspace(WorkspaceNode directory, QSet<QString> exclusions) :
            root(std::make_shared<WorkspaceNode>(std::move(directory))),
            ignoredDirectories(std::move(exclusions))
    {
    }
    std::shared_ptr<const WorkspaceNode> root;
    QSet<QString> ignoredDirectories;
    qsizetype maxFileBytes = MAX_FILE_BYTES;
    QString startupPath;
    QString startupMatchPath;
    std::optional<DirectoryIdentity> startupIdentity;
};

struct ProjectWorkspace {
    QStringList relativePath;
    QList<DirectoryIdentity> lineage;
    Workspace workspace;
};

struct ProjectOpenError {
    QString message;
    bool invalidates = false;
};

// An empty result identifies a valid path that the server does not serve.
using ProjectResolution = std::variant<std::monostate, ProjectWorkspace, ProjectOpenError>;
bool validProjectRoot(const QString& projectRoot);
ProjectResolution resolveProject(
    const Workspace& startup,
    WorkspaceMode mode,
    const QString& projectRoot,
    const std::function<bool()>& stop);
ProjectResolution
    openProject(const Workspace& startup, const QStringList& relativePath, const std::function<bool()>& stop);

enum class BinaryFile {
    ContainsNul,
    InvalidUtf8
};
using SourceRead = std::variant<QByteArray, QString, BinaryFile>;
SourceRead readText(
    const WorkspaceNode& parent,
    const QString& name,
    const WorkspaceNode& opened,
    qsizetype limit,
    const std::function<bool()>& stop = {});
SourceRead readWorkspaceFile(const Workspace& workspace, const QString& path, const std::function<bool()>& stop);
struct FileScope {
    QStringList paths;
    QStringList include;
    QStringList exclude;
    QStringList extensions;
    bool singleFile = false;
};

struct ScanOptions {
    int maxFiles = 10000;
    std::function<bool()> stop;
    const PreparedGlobs* globs = nullptr;
    bool ordered = false;
};

struct SelectedFile {
    std::shared_ptr<const WorkspaceNode> parent;
    QString name;
    WorkspaceNode node;
    qsizetype maxFileBytes = MAX_FILE_BYTES;
    SourceRead read(const std::function<bool()>& stop) &&;
};

using FileVisitor = std::function<bool(const QString&, SelectedFile)>;
enum class ScanFailure {
    File,
    Scope,
    FileLimit
};
using ScanDiagnostic = std::function<void(const QString&, const QString&, ScanFailure)>;
QString scanWorkspace(
    const Workspace& workspace,
    const FileScope& scope,
    const FileVisitor& visit,
    const ScanDiagnostic& report,
    const ScanOptions& options = {});

} // namespace treemcp
#endif // TREEMCP_WORKSPACE_HPP
