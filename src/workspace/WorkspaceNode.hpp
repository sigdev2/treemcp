#ifndef TREEMCP_WORKSPACENODE_HPP
#define TREEMCP_WORKSPACENODE_HPP

#include <QByteArray>
#include <QString>

#include <functional>
#include <optional>
#include <span>

namespace treemcp {

enum class NodeKind {
    File,
    Directory,
    Missing,
    Excluded,
    Unknown,
    Limit,
    Exhausted,
    Error
};

inline QString descriptorLimitMessage()
{
    return QStringLiteral("Workspace file descriptor limit reached");
}

struct DirectoryIdentity {
    quint64 device;
    quint64 identity;
    quint64 identityHigh = 0;
    bool operator==(const DirectoryIdentity&) const = default;
};

struct FileStamp {
    quint64 device;
    quint64 identity;
    qint64 size;
    qint64 modified;
    qint64 changed;
    qint64 modifiedFraction;
    qint64 changedFraction;
    bool operator==(const FileStamp&) const = default;
};

struct ExactChildLookup;

struct ListedChild {
    QString name;
    std::optional<NodeKind> kind;
};

// Local to one traversal. Never shared with file workers or later requests.
class ScanHandles {
public:
#ifdef Q_OS_LINUX
    ScanHandles() = default;
    ~ScanHandles();
    ScanHandles(const ScanHandles&) = delete;
    ScanHandles& operator=(const ScanHandles&) = delete;
    int procDescriptors();

private:
    int proc = -1;
#elif defined(Q_OS_WIN)
    QString parentPrefix;
#endif
};

/** Owns one native handle. Child lookup always starts from the opened directory. */
class WorkspaceNode {
public:
    static WorkspaceNode openRoot(const QString& path);
    // The optional filter inspects the entry before opening it for data access.
    // A rejected entry returns Excluded. A failed data open still returns an error.
    // Unknown asks the scanner to resolve the spelling and type by listing the parent.
    using ChildFilter = std::function<bool(NodeKind)>;
    WorkspaceNode child(const QString& component, ScanHandles* handles = nullptr) const;
    WorkspaceNode child(const QString& component, const ChildFilter& accept) const;
    // For rule files and changed-read retries, the caller has no current directory entry.
    WorkspaceNode exactChild(const QString& component, const std::function<bool()>& stop) const;
    WorkspaceNode exactDirectory(const QString& component, const std::function<bool()>& stop) const;
    void exactChildren(
        std::span<ExactChildLookup> children,
        const std::function<bool()>& stop,
        bool directoriesOnly = false,
        ListedChild* hint = nullptr) const;
    // Entry kinds are hints for filtering. Always validate opened handles before use.
    using EntryVisitor = std::function<bool(const QString& name, NodeKind kind)>;
    bool list(const EntryVisitor& visit, bool* exhausted = nullptr) const;
    ~WorkspaceNode();
    WorkspaceNode(WorkspaceNode&& other) noexcept;
    WorkspaceNode(const WorkspaceNode&) = delete;
    WorkspaceNode& operator=(const WorkspaceNode&) = delete;

    NodeKind kind() const
    {
        return nodeKind;
    }
    // Scheduling hint only. Reads always check the current file stamp.
    bool smallFileHint(size_t workers) const
    {
        // When other workers can overlap the parse with discovery, only
        // the smallest inputs justify processing on the coordinator.
        return initialBytes >= 0 && initialBytes < (workers == 1 ? 1024 : 64);
    }
    std::optional<FileStamp> stamp() const;
    std::optional<DirectoryIdentity> directoryIdentity() const;
    // Observe the selected entry relative to its pinned parent at the end of a read.
    std::optional<FileStamp> entryStamp(const WorkspaceNode& parent, const QString& name) const;
    qsizetype read(char* buffer, qsizetype size) const;

private:
    WorkspaceNode openChild(
        const QString& component,
        const ChildFilter& accept,
        bool verifyExact,
        bool directoryOnly,
        ScanHandles* handles = nullptr) const;
    explicit WorkspaceNode(NodeKind kind, qintptr handle = -1, qint64 bytes = -1) :
            nodeKind(kind),
            native(handle),
            initialBytes(bytes)
    {
    }
    NodeKind nodeKind;
    qintptr native;
    qint64 initialBytes;
};

struct ExactChildLookup {
    QString name;
    std::optional<WorkspaceNode> result = std::nullopt;
};

bool validComponent(const QString& component);
bool validSelector(const QString& path);
inline constexpr qsizetype MAX_PATH_BYTES = 4096;
inline constexpr qsizetype MAX_PATH_DEPTH = 64;
inline constexpr int MAX_DIRECTORY_ENTRIES = 100000;

} // namespace treemcp

#endif // TREEMCP_WORKSPACENODE_HPP
