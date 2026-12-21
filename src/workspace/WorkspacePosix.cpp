#include "SearchProfile.hpp"
#include "WorkspaceNode.hpp"

#include <cerrno>
#include <dirent.h>
#include <fcntl.h>
#include <QFile>
#include <QScopeGuard>
#include <QStringDecoder>
#include <sys/stat.h>
#include <unistd.h>

#ifdef Q_OS_LINUX
#include <linux/fs.h>
#include <linux/magic.h>
#include <sys/ioctl.h>
#include <sys/vfs.h>
#endif

namespace treemcp {
namespace {

// Listing opens a separate descriptor. Known children only need directory search access.
#if defined(O_PATH)
constexpr int DIRECTORY_FLAGS = O_PATH | O_DIRECTORY;
#elif defined(O_SEARCH)
constexpr int DIRECTORY_FLAGS = O_SEARCH | O_DIRECTORY;
#else
constexpr int DIRECTORY_FLAGS = O_RDONLY | O_DIRECTORY;
#endif

bool descriptorLimit()
{
    return errno == EMFILE || errno == ENFILE;
}

int openRegular(
    int parent,
    const QByteArray& name,
    [[maybe_unused]] const struct stat& expected,
    [[maybe_unused]] ScanHandles* handles)
{
#ifdef Q_OS_LINUX
    const int pinned = openat(parent, name.constData(), O_PATH | O_NOFOLLOW | O_CLOEXEC);
    if (pinned < 0) {
        return -1;
    }
    const auto releaseFile = qScopeGuard([pinned] { close(pinned); });
    struct stat info {};
    if (fstat(pinned, &info) < 0 || !S_ISREG(info.st_mode) || info.st_dev != expected.st_dev ||
        info.st_ino != expected.st_ino)
    {
        errno = ESTALE;
        return -1;
    }
    // Only a kernel fd link may upgrade the pinned object to a readable descriptor.
    ScanHandles local;
    const int proc = (handles ? *handles : local).procDescriptors();
    if (proc < 0) {
        return -1;
    }
    const int fd = openat(proc, QByteArray::number(pinned).constData(), O_RDONLY | O_NONBLOCK | O_NOCTTY | O_CLOEXEC);
    if (fd < 0 && errno == ENOENT) {
        errno = EIO; // An unavailable procfs link does not mean the workspace name was absent.
    }
    return fd;
#else
    return openat(parent, name.constData(), O_RDONLY | O_NONBLOCK | O_NOCTTY | O_NOFOLLOW | O_CLOEXEC);
#endif
}

bool exactLookup([[maybe_unused]] int directory, [[maybe_unused]] const QByteArray& name)
{
#ifdef Q_OS_LINUX
    struct statfs fs {};
    if (fstatfs(directory, &fs) != 0 ||
        (fs.f_type != EXT4_SUPER_MAGIC && fs.f_type != TMPFS_MAGIC && fs.f_type != F2FS_SUPER_MAGIC))
    {
        return false;
    }
    const int fd = openat(directory, ".", O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    if (fd >= 0) {
        int flags = 0;
        const int status = ioctl(fd, FS_IOC_GETFLAGS, &flags);
        close(fd);
        if (status == 0) {
            return !(flags & FS_CASEFOLD_FL);
        }
    }
    // With search-only access we cannot read the directory flags. These
    // filesystems fold every ASCII letter in a casefolded directory, so an
    // absent alternate spelling of an existing name rules out case folding.
    QByteArray alternate = name;
    for (char& c : alternate) {
        if ((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z')) {
            c ^= 0x20;
            struct stat entry {};
            return fstatat(directory, alternate.constData(), &entry, AT_SYMLINK_NOFOLLOW) < 0 && errno == ENOENT;
        }
    }
#endif
    return false;
}

} // namespace

WorkspaceNode::~WorkspaceNode()
{
    if (native >= 0) {
        close(static_cast<int>(native));
    }
}

WorkspaceNode WorkspaceNode::openRoot(const QString& path)
{
    const int fd = open(QFile::encodeName(path).constData(), DIRECTORY_FLAGS | O_NOFOLLOW | O_CLOEXEC);
    if (fd >= 0) {
        return WorkspaceNode(NodeKind::Directory, fd);
    }
    return WorkspaceNode(
        descriptorLimit()                                           ? NodeKind::Exhausted
            : errno == ENOENT || errno == ENOTDIR || errno == ELOOP ? NodeKind::Missing
                                                                    : NodeKind::Error);
}

#ifdef Q_OS_LINUX
ScanHandles::~ScanHandles()
{
    if (proc >= 0) {
        close(proc);
    }
}

int ScanHandles::procDescriptors()
{
    if (proc >= 0) {
        return proc;
    }
    const int fd = open("/proc/self/fd", O_PATH | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
    if (fd < 0) {
        if (!descriptorLimit()) {
            errno = EIO;
        }
        return -1;
    }
    struct statfs fs {};
    if (fstatfs(fd, &fs) < 0 || fs.f_type != PROC_SUPER_MAGIC) {
        close(fd);
        errno = EIO;
        return -1;
    }
    proc = fd;
    return proc;
}
#endif

void WorkspaceNode::exactChildren(
    std::span<ExactChildLookup> children,
    const std::function<bool()>& stop,
    bool directoriesOnly,
    ListedChild* hint) const
{
    size_t unresolved = 0;
    for (auto& lookup : children) {
        lookup.result.emplace(openChild(lookup.name, {}, true, directoriesOnly));
        unresolved += lookup.result->kind() == NodeKind::Unknown;
    }
    if (!unresolved) {
        return;
    }
    int entries = 0;
    SearchProfile::count(SearchProfile::Phase::ExactLookupFallbacks);
    bool interrupted = false;
    bool exhausted = false;
    const bool listed = list(
        [&](const QString& name, NodeKind kind) {
            SearchProfile::count(SearchProfile::Phase::ExactLookupEntries);
            interrupted = ++entries > MAX_DIRECTORY_ENTRIES || (stop && stop());
            if (interrupted) {
                return false;
            }
            if (hint && name == hint->name) {
                hint->kind = kind;
            }
            for (auto& lookup : children) {
                if (lookup.result->kind() == NodeKind::Unknown && lookup.name == name) {
                    lookup.result.emplace(openChild(name, {}, false, directoriesOnly));
                    --unresolved;
                }
            }
            return unresolved != 0;
        },
        &exhausted);
    for (auto& lookup : children) {
        if (lookup.result->kind() == NodeKind::Unknown) {
            const auto kind = exhausted                              ? NodeKind::Exhausted
                : directoriesOnly && entries > MAX_DIRECTORY_ENTRIES ? NodeKind::Limit
                : listed && !interrupted                             ? NodeKind::Missing
                                                                     : NodeKind::Error;
            lookup.result.emplace(WorkspaceNode(kind));
        }
    }
}

WorkspaceNode WorkspaceNode::openChild(
    const QString& component,
    const ChildFilter& accept,
    bool verifyExact,
    bool directoryOnly,
    ScanHandles* handles) const
{
    if (nodeKind != NodeKind::Directory || !validComponent(component)) {
        return WorkspaceNode(NodeKind::Error);
    }
    const QByteArray name = component.toUtf8();
    struct stat entry {};
    if (fstatat(static_cast<int>(native), name.constData(), &entry, AT_SYMLINK_NOFOLLOW) < 0) {
        if (directoryOnly && errno == ENAMETOOLONG) {
            return WorkspaceNode(NodeKind::Limit);
        }
        return WorkspaceNode(errno == ENOENT || errno == ENAMETOOLONG ? NodeKind::Missing : NodeKind::Error);
    }
    if (verifyExact && !exactLookup(static_cast<int>(native), name)) {
        return WorkspaceNode(NodeKind::Unknown);
    }
    if (!S_ISREG(entry.st_mode) && !S_ISDIR(entry.st_mode)) {
        return WorkspaceNode(NodeKind::Excluded);
    }
    const bool directory = S_ISDIR(entry.st_mode);
    if (directoryOnly && !directory) {
        return WorkspaceNode(NodeKind::Missing);
    }
    if (accept && !accept(directory ? NodeKind::Directory : NodeKind::File)) {
        return WorkspaceNode(NodeKind::Excluded);
    }
    const int parent = static_cast<int>(native);
    const int fd = directory ? openat(parent, name.constData(), DIRECTORY_FLAGS | O_NOFOLLOW | O_CLOEXEC)
                             : openRegular(parent, name, entry, handles);
    if (fd < 0) {
        return WorkspaceNode(
            descriptorLimit()     ? NodeKind::Exhausted
                : errno == ENOENT ? NodeKind::Missing
                                  : NodeKind::Error);
    }
    struct stat opened {};
    if (fstat(fd, &opened) < 0 || opened.st_dev != entry.st_dev || opened.st_ino != entry.st_ino ||
        !(directory ? S_ISDIR(opened.st_mode) : S_ISREG(opened.st_mode)))
    {
        close(fd);
        return WorkspaceNode(NodeKind::Error);
    }
    return WorkspaceNode(S_ISDIR(opened.st_mode) ? NodeKind::Directory : NodeKind::File, fd, opened.st_size);
}

bool WorkspaceNode::list(const EntryVisitor& visit, bool* exhausted) const
{
    // A new open file description gives this iterator an independent offset.
    const int fd = openat(static_cast<int>(native), ".", O_RDONLY | O_DIRECTORY | O_CLOEXEC | O_NOFOLLOW);
    if (fd < 0) {
        if (exhausted) {
            *exhausted = descriptorLimit();
        }
        return false;
    }
    DIR* directory = fdopendir(fd);
    if (!directory) {
        if (exhausted) {
            *exhausted = descriptorLimit();
        }
        close(fd);
        return false;
    }
    const auto guard = qScopeGuard([directory]() { closedir(directory); });
    for (;;) {
        errno = 0;
        const dirent* entry = readdir(directory);
        if (!entry) {
            return errno == 0;
        }
        const QByteArrayView name(entry->d_name);
        QStringDecoder decoder(
            QStringDecoder::Utf8,
            QStringDecoder::Flag::ConvertInitialBom | QStringDecoder::Flag::Stateless);
        const QString decoded = decoder.decode(name);
        unsigned int type = entry->d_type;
        if (type == DT_UNKNOWN) {
            struct stat info {};
            if (fstatat(fd, entry->d_name, &info, AT_SYMLINK_NOFOLLOW) == 0) {
                type = IFTODT(info.st_mode);
            }
        }
        const NodeKind kind = type == DT_DIR ? NodeKind::Directory
            : type == DT_REG                 ? NodeKind::File
            : type == DT_UNKNOWN             ? NodeKind::Unknown
                                             : NodeKind::Excluded;
        // Even an undecodable dot-prefixed name is outside the visible search scope.
        const bool hiddenInvalid = decoder.hasError() && name.startsWith('.');
        if (!visit(decoder.hasError() ? QString() : decoded, hiddenInvalid ? NodeKind::Excluded : kind)) {
            return true;
        }
    }
}

namespace {

FileStamp fileStamp(const struct stat& info)
{
#ifdef Q_OS_MACOS
    const auto modified = info.st_mtimespec;
    const auto changed = info.st_ctimespec;
#else
    const auto modified = info.st_mtim;
    const auto changed = info.st_ctim;
#endif
    return FileStamp { info.st_dev,    info.st_ino,      info.st_size,   modified.tv_sec,
                       changed.tv_sec, modified.tv_nsec, changed.tv_nsec };
}

} // namespace

std::optional<FileStamp> WorkspaceNode::stamp() const
{
    struct stat info {};
    if (fstat(static_cast<int>(native), &info) < 0 || !S_ISREG(info.st_mode)) {
        return std::nullopt;
    }
    return fileStamp(info);
}

std::optional<DirectoryIdentity> WorkspaceNode::directoryIdentity() const
{
    struct stat info {};
    // Looking up "." requires search access, including on descriptors opened with O_PATH.
    if (kind() != NodeKind::Directory || fstatat(static_cast<int>(native), ".", &info, AT_SYMLINK_NOFOLLOW) < 0) {
        return std::nullopt;
    }
    return DirectoryIdentity { info.st_dev, info.st_ino };
}

std::optional<FileStamp> WorkspaceNode::entryStamp(const WorkspaceNode& parent, const QString& name) const
{
    struct stat info {};
    if (!validComponent(name) ||
        fstatat(static_cast<int>(parent.native), name.toUtf8().constData(), &info, AT_SYMLINK_NOFOLLOW) < 0 ||
        !S_ISREG(info.st_mode))
    {
        return std::nullopt;
    }
    return fileStamp(info);
}

qsizetype WorkspaceNode::read(char* buffer, qsizetype size) const
{
    ssize_t count;
    do {
        count = ::read(static_cast<int>(native), buffer, static_cast<size_t>(size));
    } while (count < 0 && errno == EINTR);
    return count;
}

} // namespace treemcp
