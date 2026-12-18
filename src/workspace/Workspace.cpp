#include "Workspace.hpp"

#include <array>
#include <QDir>
#include <QFileInfo>
#include <QStringList>

#ifdef Q_OS_WIN
#include <qt_windows.h>
#endif

namespace treemcp {
namespace {

struct AbsolutePath {
    QString volume;
    QStringList components;
};

std::optional<AbsolutePath> parseAbsolutePath(QString path)
{
    if (!path.isValidUtf16() || path.toUtf8().size() > MAX_PATH_BYTES || path.contains(QChar::Null)) {
        return std::nullopt;
    }
    AbsolutePath result;
#ifdef Q_OS_WIN
    path.replace('\\', '/');
    if (path.startsWith("//?/") || path.startsWith("//./")) {
        return std::nullopt;
    }
    if (path.startsWith("//")) {
        const auto pieces = path.sliced(2).split('/');
        if (pieces.size() < 2 || !validComponent(pieces.at(0)) || !validComponent(pieces.at(1))) {
            return std::nullopt;
        }
        result.volume = QStringLiteral("//") + pieces.at(0) + '/' + pieces.at(1);
        result.components = pieces.sliced(2);
    } else {
        if (path.size() < 3 || path.at(1) != ':' || path.at(2) != '/' ||
            !QStringLiteral("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz").contains(path.front()))
        {
            return std::nullopt;
        }
        result.volume = path.first(2);
        result.components = path.sliced(3).split('/');
    }
#else
    if (!path.startsWith('/')) {
        return std::nullopt;
    }
    result.volume = QStringLiteral("/");
    result.components = path.sliced(1).split('/');
#endif
    // Allow redundant separators and "." without ever interpreting "..".
    result.components.removeAll(QString());
    result.components.removeAll(QStringLiteral("."));
#ifdef Q_OS_WIN
    if (!std::all_of(result.components.cbegin(), result.components.cend(), validComponent)) {
#else
    if (result.components.contains(QStringLiteral(".."))) {
#endif
        return std::nullopt;
    }
    return result;
}

bool sameVolume(const QString& first, const QString& second)
{
#ifdef Q_OS_WIN
    // Drive and UNC volume names are independent of directory case settings.
    return CompareStringOrdinal(
               reinterpret_cast<LPCWCH>(first.utf16()),
               static_cast<int>(first.size()),
               reinterpret_cast<LPCWCH>(second.utf16()),
               static_cast<int>(second.size()),
               TRUE) == CSTR_EQUAL;
#else
    return first == second;
#endif
}

std::optional<SourceRead> readOnce(
    const WorkspaceNode& parent,
    const QString& name,
    const WorkspaceNode& file,
    qsizetype limit,
    const std::function<bool()>& stop)
{
    const auto before = file.stamp();
    if (!before || before->size < 0) {
        return QStringLiteral("Cannot inspect workspace file");
    }
    if (before->size > limit) {
        if (file.entryStamp(parent, name) != before) {
            return std::nullopt;
        }
        return QStringLiteral("Workspace file exceeds byte limit");
    }
    QByteArray bytes;
    bytes.reserve(before->size);
    std::array<char, 65536> buffer;
    while (bytes.size() <= before->size) {
        if (stop && stop()) {
            return QStringLiteral("Workspace read interrupted");
        }
        const qsizetype count =
            file.read(buffer.data(), std::min<qsizetype>(buffer.size(), before->size - bytes.size() + 1));
        if (count < 0) {
            return QStringLiteral("Cannot read workspace file");
        }
        if (count == 0) {
            break;
        }
        // A growth probe must not double the reserved buffer before retrying.
        if (count > before->size - bytes.size()) {
            return std::nullopt;
        }
        bytes.append(buffer.data(), count);
    }
    if (file.entryStamp(parent, name) != before || bytes.size() != before->size) {
        return std::nullopt;
    }
    // Other control bytes can be valid in source literals and ignore-file comments.
    if (bytes.contains('\0')) {
        return BinaryFile::ContainsNul;
    }
    if (!bytes.isValidUtf8()) {
        return BinaryFile::InvalidUtf8;
    }
    return bytes;
}

} // namespace

Workspace::Workspace(const QString& directory, QSet<QString> exclusions) :
        ignoredDirectories(std::move(exclusions)),
        startupPath(directory.isEmpty() ? directory : QDir(directory).absolutePath()),
        startupMatchPath(startupPath)
{
#ifndef Q_OS_WIN
    // Parent components follow the filesystem's directory resolution, including
    // symlinks in the operator-supplied prefix. QDir::absolutePath cleans them lexically.
    if (directory.split('/').contains(QStringLiteral(".."))) {
        startupPath = QDir::isAbsolutePath(directory) ? directory : QDir::currentPath() + '/' + directory;
        startupMatchPath = QFileInfo(startupPath).canonicalFilePath();
    }
#endif
    root = std::make_shared<WorkspaceNode>(WorkspaceNode::openRoot(startupPath));
    startupIdentity = root->directoryIdentity();
}

bool validProjectRoot(const QString& projectRoot)
{
    return parseAbsolutePath(projectRoot).has_value();
}

ProjectResolution resolveProject(
    const Workspace& startup,
    WorkspaceMode mode,
    const QString& projectRoot,
    const std::function<bool()>& stop)
{
    const auto requested = parseAbsolutePath(projectRoot);
    if (!requested) {
        return ProjectOpenError { QStringLiteral("Expected an unambiguous absolute projectRoot without '..'") };
    }
    const auto configured = parseAbsolutePath(startup.startupMatchPath);
    if (!configured || !startup.startupIdentity) {
        return ProjectOpenError { QStringLiteral("Cannot identify the startup workspace directory") };
    }
    const auto depth = configured->components.size();
    const bool selectsStartupRoot = requested->components.size() == depth;
    if (!sameVolume(configured->volume, requested->volume) || requested->components.size() < depth ||
        !std::equal(configured->components.cbegin(), configured->components.cend(), requested->components.cbegin()) ||
        selectsStartupRoot != (mode == WorkspaceMode::Project))
    {
        return {};
    }
    return openProject(startup, requested->components.sliced(depth), stop);
}

ProjectResolution
    openProject(const Workspace& startup, const QStringList& relativePath, const std::function<bool()>& stop)
{
    if (relativePath.size() > MAX_PATH_DEPTH) {
        return ProjectOpenError { QStringLiteral("Project directory depth limit exceeded") };
    }
    if (stop()) {
        return ProjectOpenError { QStringLiteral("Project directory check interrupted") };
    }
    const auto currentRoot = WorkspaceNode::openRoot(startup.startupPath);
    if (currentRoot.kind() == NodeKind::Exhausted) {
        return ProjectOpenError { descriptorLimitMessage() };
    }
    const auto identity = currentRoot.directoryIdentity();
    if (!identity) {
        return ProjectOpenError { QStringLiteral("Cannot verify the startup workspace directory"),
                                  currentRoot.kind() == NodeKind::Missing || currentRoot.kind() == NodeKind::Excluded };
    }
    if (identity != startup.startupIdentity) {
        return ProjectOpenError { QStringLiteral("Startup workspace directory has changed"), true };
    }
    if (startup.startupMatchPath != startup.startupPath) {
        const auto named = WorkspaceNode::openRoot(startup.startupMatchPath);
        const auto namedIdentity = named.directoryIdentity();
        if (!namedIdentity || namedIdentity != identity) {
            return ProjectOpenError { QStringLiteral("Cannot verify the resolved startup workspace directory"),
                                      namedIdentity.has_value() || named.kind() == NodeKind::Missing ||
                                          named.kind() == NodeKind::Excluded };
        }
    }
    ProjectWorkspace project { relativePath, {}, startup };
    for (const auto& part : relativePath) {
        if (stop()) {
            return ProjectOpenError { QStringLiteral("Project directory check interrupted") };
        }
        if (!validComponent(part)) {
            return ProjectOpenError { QStringLiteral("Project path uses an unsupported directory name") };
        }
        if (part.startsWith('.') || startup.ignoredDirectories.contains(part)) {
            return ProjectOpenError { QStringLiteral("Project path uses an excluded directory: %1").arg(part), true };
        }
        auto child = project.workspace.root->exactDirectory(part, stop);
        if (child.kind() == NodeKind::Exhausted) {
            return ProjectOpenError { descriptorLimitMessage() };
        }
        if (child.kind() == NodeKind::Missing) {
            return {};
        }
        if (child.kind() == NodeKind::Excluded) {
            return ProjectOpenError {
                QStringLiteral("Project path uses a link, reparse point, or excluded entry: %1").arg(part),
                true
            };
        }
        if (child.kind() == NodeKind::Limit) {
            return ProjectOpenError { QStringLiteral("Project directory lookup limit exceeded at: %1").arg(part) };
        }
        const auto childIdentity = child.directoryIdentity();
        if (!childIdentity) {
            return ProjectOpenError { QStringLiteral("Cannot access project directory: %1").arg(part) };
        }
        project.lineage.append(*childIdentity);
        project.workspace.root = std::make_shared<WorkspaceNode>(std::move(child));
    }
    return project;
}

SourceRead readText(
    const WorkspaceNode& parent,
    const QString& name,
    const WorkspaceNode& opened,
    qsizetype limit,
    const std::function<bool()>& stop)
{
    if (auto result = readOnce(parent, name, opened, limit, stop)) {
        return *result;
    }
    const auto replacement = parent.exactChild(name, stop);
    if (replacement.kind() == NodeKind::File) {
        if (auto result = readOnce(parent, name, replacement, limit, stop)) {
            return *result;
        }
    }
    return QStringLiteral("Workspace file changed during read");
}

} // namespace treemcp
