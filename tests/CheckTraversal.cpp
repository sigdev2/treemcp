#include "Tools.hpp"
#include "Workspace.hpp"
#include "Scheduler.hpp"

#include <cerrno>
#include <cstdarg>
#include <cstdio>
#include <cstring>
#include <dirent.h>
#include <fcntl.h>
#include <linux/magic.h>
#include <QCoreApplication>
#include <QDir>
#include <QFile>
#include <QHash>
#include <QJsonArray>
#include <QRegularExpression>
#include <QTemporaryDir>
#include <sys/stat.h>
#include <sys/vfs.h>

namespace {

// Supply an ordered directory stream without creating 100,000 files on disk.
// The final entry is a real file whose filesystem type must be resolved by stat.
int markerPosition = 0;
int listed = 0;
int endError = 0;
bool changeIdentity = false;
bool countLookups = false;
QHash<QByteArray, int> lookups;
int unknownFailures = 0;
int fileOpens = 0;
int dataOpensByName = 0;
bool forceListing = false;
bool rejectProc = false;
int procChecks = 0;
int directoryOpens = 0;
bool globMatchFailure = false;
thread_local int globChecks = 0;
int openFailure = 0;
QList<std::pair<QByteArray, unsigned char>> entries;

void observeOpen(const char* name, int flags)
{
    if (forceListing && std::strcmp(name, ".") == 0) {
        ++directoryOpens;
    }
    if (countLookups && (std::strcmp(name, "ignored.txt") == 0 || std::strcmp(name, "marker.py") == 0)) {
        ++fileOpens;
        if (!(flags & O_PATH)) {
            ++dataOpensByName;
        }
    }
}

} // namespace

extern "C" bool __real__ZNK23QRegularExpressionMatch7isValidEv(const QRegularExpressionMatch* match);
extern "C" bool __wrap__ZNK23QRegularExpressionMatch7isValidEv(const QRegularExpressionMatch* match);
extern "C" bool __wrap__ZNK23QRegularExpressionMatch7isValidEv(const QRegularExpressionMatch* match)
{
    ++globChecks;
    return !globMatchFailure && __real__ZNK23QRegularExpressionMatch7isValidEv(match);
}

extern "C" int __real_fstat(int fd, struct stat* info);
extern "C" int __real_fstatfs(int fd, struct statfs* fs);
extern "C" int __wrap_fstatfs(int fd, struct statfs* fs);
extern "C" int __wrap_fstatfs(int fd, struct statfs* fs)
{
    const int result = __real_fstatfs(fd, fs);
    if (result == 0 && fs->f_type == PROC_SUPER_MAGIC) {
        ++procChecks;
    }
    if (result == 0 && rejectProc && fs->f_type == PROC_SUPER_MAGIC) {
        fs->f_type = TMPFS_MAGIC;
    } else if (result == 0 && forceListing && fs->f_type != PROC_SUPER_MAGIC) {
        fs->f_type = OVERLAYFS_SUPER_MAGIC;
    }
    return result;
}
extern "C" int __wrap_fstat(int fd, struct stat* info);
extern "C" int __real_fstatat(int fd, const char* name, struct stat* info, int flags);
extern "C" int __wrap_fstatat(int fd, const char* name, struct stat* info, int flags);
extern "C" int __real_openat(int fd, const char* name, int flags, ...);
extern "C" int __wrap_openat(int fd, const char* name, int flags, ...);

extern "C" int __wrap_openat(int fd, const char* name, int flags, ...)
{
    if (openFailure && std::strcmp(name, "marker.py") == 0) {
        errno = openFailure;
        return -1;
    }
    observeOpen(name, flags);
    if ((flags & O_CREAT) != 0 || (flags & O_TMPFILE) == O_TMPFILE) {
        va_list arguments;
        va_start(arguments, flags);
        const auto mode = va_arg(arguments, mode_t);
        va_end(arguments);
        return __real_openat(fd, name, flags, mode);
    }
    return __real_openat(fd, name, flags);
}

#ifdef __GLIBC__
// Fortified glibc builds can route openat calls with runtime flags through this entry point.
extern "C" int __real___openat_2(int fd, const char* name, int flags);
extern "C" int __wrap___openat_2(int fd, const char* name, int flags);

extern "C" int __wrap___openat_2(int fd, const char* name, int flags)
{
    if (openFailure && std::strcmp(name, "marker.py") == 0) {
        errno = openFailure;
        return -1;
    }
    observeOpen(name, flags);
    return __real___openat_2(fd, name, flags);
}
#endif

extern "C" int __wrap_fstatat(int fd, const char* name, struct stat* info, int flags)
{
    if (countLookups) {
        ++lookups[QByteArray(name)];
    }
    if (unknownFailures && std::strcmp(name, "marker.py") == 0) {
        --unknownFailures;
        errno = EACCES;
        return -1;
    }
    return __real_fstatat(fd, name, info, flags);
}

extern "C" int __wrap_fstat(int fd, struct stat* info)
{
    const int status = __real_fstat(fd, info);
    if (status == 0 && changeIdentity && S_ISREG(info->st_mode)) {
        // Model an opened regular file differing from the preceding fstatat observation.
        ++info->st_ino;
        changeIdentity = false;
    }
    return status;
}

extern "C" dirent* __real_readdir(DIR* directory);
extern "C" dirent* __wrap_readdir(DIR* directory);

extern "C" dirent* __wrap_readdir(DIR* directory)
{
    if (!entries.isEmpty()) {
        if (listed == entries.size()) {
            errno = 0;
            return nullptr;
        }
        static dirent entry {};
        const auto& [name, type] = entries.at(listed++);
        entry.d_type = type;
        std::snprintf(entry.d_name, sizeof(entry.d_name), "%s", name.constData());
        return &entry;
    }
    if (!markerPosition) {
        return __real_readdir(directory);
    }
    if (listed == markerPosition) {
        errno = endError;
        return nullptr;
    }
    static dirent entry {};
    ++listed;
    if (listed == markerPosition) {
        entry.d_type = DT_UNKNOWN;
        std::snprintf(entry.d_name, sizeof(entry.d_name), "marker.py");
    } else {
        entry.d_type = DT_REG;
        std::snprintf(entry.d_name, sizeof(entry.d_name), "skip%d.txt", listed);
    }
    return &entry;
}

namespace {

bool checkResume()
{
    QTemporaryDir root;
    QDir dir(root.path());
    const auto populate = [&] {
        for (const auto* path : { "parent/deep/one", "parent/deep/two" }) {
            QFile file(dir.filePath(QString::fromLatin1(path) + "/found.py"));
            if (!dir.mkpath(QString::fromLatin1(path)) || !file.open(QIODevice::WriteOnly)) {
                return false;
            }
        }
        return true;
    };
    if (!root.isValid() || !populate()) {
        return false;
    }
    const treemcp::Workspace workspace(root.path(), {});
    for (const bool replace : { false, true }) {
        int hits = 0;
        QStringList diagnostics;
        const auto error = treemcp::scanWorkspace(
            workspace, { { "parent/deep" }, {}, {}, { ".py" } },
            [&](const QString&, treemcp::SelectedFile) {
                ++hits;
                return !replace || hits != 1 || (dir.rename("parent/deep", "saved") && populate());
            },
            [&](const QString& path, const QString& message, treemcp::ScanFailure) {
                diagnostics.append(path + ": " + message);
            });
        if (!error.isEmpty() || hits != (replace ? 1 : 2) ||
            (replace ? diagnostics != QStringList { "parent/deep: Cannot verify workspace directory after descent" }
                     : !diagnostics.isEmpty())) {
            return false;
        }
    }
    return true;
}

} // namespace

int main(int argc, char** argv)
{
    QCoreApplication application(argc, argv);
    if (!checkResume()) {
        return 1;
    }
    QTemporaryDir directory;
    QFile marker(directory.filePath("marker.py"));
    if (!directory.isValid() || !marker.open(QIODevice::WriteOnly) || marker.write("present") != 7) {
        return 1;
    }
    marker.close();
    const treemcp::Workspace workspace { treemcp::WorkspaceNode::openRoot(directory.path()), {} };
    globMatchFailure = true;
    for (const bool include : { true, false }) {
        treemcp::FileScope filterScope { { "marker.py" }, {}, {}, { ".py" } };
        (include ? filterScope.include : filterScope.exclude).append("*.py");
        QStringList diagnostics;
        bool visited = false;
        const auto error = treemcp::scanWorkspace(
            workspace,
            filterScope,
            [&](const QString&, treemcp::SelectedFile) {
                visited = true;
                return true;
            },
            [&](const QString& path, const QString& message, treemcp::ScanFailure) {
                diagnostics.append(path + ": " + message);
            });
        if (!error.isEmpty() || visited || diagnostics != QStringList { "marker.py: Cannot match workspace glob" }) {
            return 1;
        }
    }
    globMatchFailure = false;
    // Cancellation between two globs must skip the second match without a diagnostic.
    globChecks = 0;
    bool unexpected = false;
    const auto cancelledScan = treemcp::scanWorkspace(
        workspace, { { "marker.py" }, { "*.txt", "*.py" }, {}, { ".py" } },
        [&](const QString&, treemcp::SelectedFile) {
            unexpected = true;
            return false;
        },
        [&](const QString&, const QString&, treemcp::ScanFailure) { unexpected = true; },
        { 10, [] { return globChecks > 0; } });
    if (!cancelledScan.isEmpty() || unexpected || globChecks != 1) {
        return 1;
    }
    if (!QDir(directory.path()).mkdir("dir") || !QFile::copy(marker.fileName(), directory.filePath("dir/marker.py")) ||
        !QFile::copy(marker.fileName(), directory.filePath("z.py")) ||
        !QFile::copy(marker.fileName(), directory.filePath("ignored.txt"))) {
        return 1;
    }
    changeIdentity = true;
    if (workspace.root->child(QStringLiteral("marker.py")).kind() != treemcp::NodeKind::Error || changeIdentity) {
        return 1;
    }
    std::puts("POSIX rejected a mismatched inode at opened-handle validation");
    const treemcp::FileScope scope { { "dir" }, {}, {}, { ".py" } };
    const auto scan =
        [&](int position, int error, const QStringList& expectedMessages, const QStringList& expectedFiles) {
            markerPosition = position;
            endError = error;
            listed = 0;
            QStringList files;
            QStringList messages;
            const auto problem = treemcp::scanWorkspace(
                workspace,
                scope,
                [&](const QString& path, treemcp::SelectedFile file) {
                    const auto data = std::move(file).read({});
                    const auto* bytes = std::get_if<QByteArray>(&data);
                    files.append(bytes && *bytes == "present" ? path : QStringLiteral("unexpected content"));
                    return true;
                },
                [&](const QString& path, const QString& message, treemcp::ScanFailure failure) {
                    messages.append(failure != treemcp::ScanFailure::File ? path + ": " + message : message);
                });
            markerPosition = 0;
            return problem.isEmpty() && files == expectedFiles && messages == expectedMessages && listed == position;
        };
    if (!scan(100000, 0, {}, { "dir/marker.py" }) ||
        !scan(100001, 0, { "dir: Directory entry limit exceeded" }, {}) ||
        !scan(1, EIO, { "dir: Cannot enumerate workspace directory" }, { "dir/marker.py" })) {
        return 1;
    }
    QStringList files;
    QStringList diagnostics;
    const auto selection = [&](const QStringList& paths, int maxFiles) {
        files.clear();
        diagnostics.clear();
        lookups.clear();
        listed = 0;
        fileOpens = 0;
        const auto error = treemcp::scanWorkspace(
            workspace, { paths, {}, {}, { ".py" } },
            [&](const QString& path, treemcp::SelectedFile) { files.append(path); return true; },
            [&](const QString& path, const QString& message, treemcp::ScanFailure) {
                diagnostics.append(path + ": " + message);
            }, { maxFiles, {} });
        return error.isEmpty();
    };
    countLookups = true;
    markerPosition = 100001;
    if (!selection({ "dir/marker.py" }, 10) || listed != 0 || files != QStringList { "dir/marker.py" } ||
        !diagnostics.isEmpty() || lookups.value("dir") != 1 || lookups.value("marker.py") != 1 || fileOpens != 1 ||
        dataOpensByName != 0)
    {
        return 1;
    }
    if (!selection({ "ignored.txt" }, 10) || listed != 0 || !files.isEmpty() || !diagnostics.isEmpty() ||
        lookups.value("ignored.txt") != 1 || fileOpens != 0) {
        return 1;
    }
    markerPosition = 0;
    entries = { { "z.py", DT_REG }, { "marker.py", DT_REG } };
    // Siblings share the verified procfs handle. The next traversal must
    // verify a fresh handle, and a failed check must never be reused.
    procChecks = 0;
    if (!selection({ "." }, 10) || files != QStringList { "z.py", "marker.py" } ||
        !diagnostics.isEmpty() || procChecks != 1) {
        return 1;
    }
    rejectProc = true;
    if (!selection({ "." }, 10) || !files.isEmpty() || diagnostics.size() != 2 || procChecks != 3) {
        return 1;
    }
    rejectProc = false;
    if (!selection({ "marker.py", "z.py" }, 1) || files != QStringList { "z.py" } || listed != 2 ||
        diagnostics != QStringList { "marker.py: Workspace file limit exceeded" }) {
        return 1;
    }
    QFile empty(directory.filePath("empty.py"));
    if (!empty.open(QIODevice::WriteOnly)) {
        return 1;
    }
    empty.close();
    countLookups = false;
    const auto fileLimit = [&](bool batch) {
        // The synthetic stream fills the single tool's fixed limit with a real empty file.
        entries = QList<std::pair<QByteArray, unsigned char>>(batch ? 0 : 9999, { "empty.py", DT_REG });
        entries.append({ "z.py", DT_REG });
        entries.append({ "marker.py", DT_REG });
        listed = 0;
        const QJsonObject query { { "language", "python" }, { "query", "(identifier) @name" } };
        QJsonObject args = batch ? QJsonObject {
            { "paths", QJsonArray { "marker.py", "z.py" } },
            { "queries", QJsonArray { QJsonObject { { "id", "py" }, { "language", "python" },
                                                    { "query", "(identifier) @name" } } } },
            { "maxFiles", 1 }
        } : query;
        if (!batch) {
            args.insert("paths", QJsonArray { "." });
        }
        treemcp::Scheduler scheduler(1);
        treemcp::FileJobs jobs;
        std::atomic_bool cancelled = false;
        const treemcp::Tools::Catalog catalog;
        const auto reply = catalog.call(1, { { "name", batch ? "batch_search" : "structural_search" },
                                              { "arguments", args } },
            [&](const QString& name, const QJsonObject& arguments) {
                return treemcp::Tools::execute(
                    1, name, arguments, workspace, { cancelled, std::chrono::steady_clock::now() + std::chrono::seconds(20) },
                    scheduler, &jobs);
            });
        if (!reply) {
            return false;
        }
        const auto data = reply->value("result").toObject().value("structuredContent").toObject();
        const auto matches = (batch ? data.value("items").toArray().at(0).toObject() : data).value("matches").toArray();
        return listed == entries.size() && data.value("incomplete") == true && matches.size() == 1 &&
            matches.at(0).toObject().value("path") == "z.py" &&
            data.value("diagnostics").toArray() == QJsonArray { QJsonObject {
                { "path", "marker.py" }, { "message", "Workspace file limit exceeded" } } };
    };
    if (!fileLimit(false) || !fileLimit(true)) {
        return 1;
    }
    countLookups = true;
    entries = { { "pipe.py", DT_FIFO }, { "link.py", DT_LNK }, { "marker.py", DT_UNKNOWN } };
    for (int failures : { 0, 1, 2 }) {
        unknownFailures = failures;
        if (!selection({ "." }, 10) || lookups.value("marker.py") != 2 || lookups.contains("pipe.py") ||
            lookups.contains("link.py") || (failures == 2 ? (!files.isEmpty() || diagnostics.size() != 1)
                                                           : (files.size() != 1 || !diagnostics.isEmpty()))) {
            return 1;
        }
    }
    entries.clear();
    for (const int failure : { EMFILE, ENFILE }) {
        openFailure = failure;
        if (!selection({ "marker.py" }, 10) || !files.isEmpty() ||
            diagnostics != QStringList { "marker.py: Workspace file descriptor limit reached" }) {
            return 1;
        }
    }
    openFailure = 0;
    // Force exact-spelling fallback even on an ext4 test host. Both rule
    // files must be resolved from one listing, in either directory order.
    for (const auto* name : { ".gitignore", ".ignore" }) {
        QFile rule(directory.filePath(QString::fromLatin1(name)));
        if (!rule.open(QIODevice::WriteOnly)) {
            return 1;
        }
    }
    forceListing = true;
    entries = { { ".ignore", DT_REG }, { ".gitignore", DT_REG } };
    listed = 0;
    treemcp::ExactChildLookup rules[] { { QStringLiteral(".gitignore") }, { QStringLiteral(".ignore") } };
    workspace.root->exactChildren(rules, {});
    if (rules[0].result->kind() != treemcp::NodeKind::File || rules[1].result->kind() != treemcp::NodeKind::File ||
        listed != 2 || directoryOpens != 1)
    {
        return 1;
    }
    // Do not reopen a listing or open the source before applying the rules.
    entries = { { ".ignore", DT_REG }, { "marker.py", DT_REG }, { ".gitignore", DT_REG } };
    directoryOpens = 0;
    if (!selection({ "marker.py" }, 10) || files != QStringList { "marker.py" } ||
        !diagnostics.isEmpty() || directoryOpens != 1 || fileOpens != 1) {
        return 1;
    }
    QFile ignore(directory.filePath(".ignore"));
    if (!ignore.open(QIODevice::WriteOnly) || ignore.write("marker.py\n") != 10) {
        return 1;
    }
    ignore.close();
    if (!selection({ "marker.py" }, 10) || !files.isEmpty() || !diagnostics.isEmpty() || fileOpens) {
        return 1;
    }
    rejectProc = true;
    if (workspace.root->child(QStringLiteral("marker.py")).kind() != treemcp::NodeKind::Error ||
        !selection({ "marker.py" }, 10) || !files.isEmpty() ||
        diagnostics != QStringList { ".: Cannot open regular .gitignore" })
    {
        return 1;
    }
    return 0;
}
