#include "WorkspaceNode.hpp"

#include <array>
#include <cstring>
#include <QDir>
#include <QScopeGuard>

#include <string>
#include <windows.h>
#include <winternl.h>

namespace treemcp {
namespace {

QString finalName(HANDLE handle)
{
    // Both sides of the comparison use the normalized device path. Avoid
    // resolving drive letters and a separate length probe on every open.
    constexpr DWORD flags = FILE_NAME_NORMALIZED | VOLUME_NAME_NT;
    wchar_t local[512];
    const DWORD size = GetFinalPathNameByHandleW(handle, local, std::size(local), flags);
    if (size == 0 || size > 32768) {
        return {};
    }
    if (size < std::size(local)) {
        return QString::fromWCharArray(local, size);
    }
    std::wstring buffer(size, L'\0');
    const DWORD count = GetFinalPathNameByHandleW(handle, buffer.data(), size, flags);
    if (count == 0 || count >= size) {
        return {};
    }
    return QString::fromWCharArray(buffer.data(), count);
}

std::optional<NodeKind>
    nameError(HANDLE directory, HANDLE handle, const QString& component, ScanHandles* siblings = nullptr)
{
    const QString actual = finalName(handle);
    if (actual.isEmpty()) {
        return NodeKind::Error;
    }
    const auto matches = [&](const QString& prefix) {
        return actual.size() == prefix.size() + component.size() && actual.startsWith(prefix) &&
            actual.endsWith(component);
    };
    if (siblings && !siblings->parentPrefix.isEmpty() && matches(siblings->parentPrefix)) {
        return std::nullopt;
    }
    // Recheck the parent on any mismatch, including a renamed ancestor.
    QString parent = finalName(directory);
    if (parent.isEmpty()) {
        return NodeKind::Error;
    }
    if (!parent.endsWith('\\')) {
        parent += '\\';
    }
    if (matches(parent)) {
        if (siblings) {
            siblings->parentPrefix = parent;
        }
        return std::nullopt;
    }
    if (actual.startsWith(parent) &&
        QStringView(actual).sliced(parent.size()).compare(component, Qt::CaseInsensitive) == 0)
    {
        return NodeKind::Missing;
    }
    return NodeKind::Error;
}

NTSTATUS openRelative(
    HANDLE parent,
    const QString& component,
    ULONG flags,
    HANDLE& handle,
    ULONG sharing = FILE_SHARE_READ,
    ACCESS_MASK access = FILE_READ_DATA)
{
    std::wstring name = component.toStdWString();
    const auto bytes = static_cast<USHORT>(name.size() * sizeof(wchar_t));
    UNICODE_STRING leaf { bytes, bytes, name.data() };
    OBJECT_ATTRIBUTES attributes {};
    attributes.Length = sizeof(attributes);
    attributes.RootDirectory = parent;
    attributes.ObjectName = &leaf;
    IO_STATUS_BLOCK statusBlock {};
    return NtCreateFile(
        &handle,
        access | FILE_READ_ATTRIBUTES | SYNCHRONIZE,
        &attributes,
        &statusBlock,
        nullptr,
        0,
        sharing,
        FILE_OPEN,
        FILE_SYNCHRONOUS_IO_NONALERT | FILE_OPEN_REPARSE_POINT | flags,
        nullptr,
        0);
}

bool diskInfo(HANDLE handle, BY_HANDLE_FILE_INFORMATION& info, bool needIdentity = true)
{
    if (GetFileType(handle) != FILE_TYPE_DISK) {
        return false;
    }
    // A listed child needs its actual attributes here. Full identity is
    // checked in the read stamp, or now if comparing two opened handles.
    FILE_BASIC_INFO basic {};
    if (!needIdentity && GetFileInformationByHandleEx(handle, FileBasicInfo, &basic, sizeof(basic))) {
        info.dwFileAttributes = basic.FileAttributes;
        return true;
    }
    return GetFileInformationByHandle(handle, &info);
}

NodeKind entryKind(DWORD attributes, bool ruleFile)
{
    if ((attributes & (FILE_ATTRIBUTE_DEVICE | FILE_ATTRIBUTE_REPARSE_POINT)) ||
        ((attributes & FILE_ATTRIBUTE_HIDDEN) && !ruleFile))
    {
        return NodeKind::Excluded;
    }
    return attributes & FILE_ATTRIBUTE_DIRECTORY ? NodeKind::Directory : NodeKind::File;
}

} // namespace

WorkspaceNode::~WorkspaceNode()
{
    if (native != -1) {
        CloseHandle(reinterpret_cast<HANDLE>(native));
    }
}

WorkspaceNode WorkspaceNode::openRoot(const QString& path)
{
    if (path.isEmpty()) {
        return WorkspaceNode(NodeKind::Error);
    }
    const auto name = QDir::toNativeSeparators(QDir(path).absolutePath()).toStdWString();
    const HANDLE handle = CreateFileW(
        name.c_str(),
        FILE_TRAVERSE | FILE_READ_ATTRIBUTES,
        FILE_SHARE_READ | FILE_SHARE_WRITE,
        nullptr,
        OPEN_EXISTING,
        FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OPEN_REPARSE_POINT,
        nullptr);
    BY_HANDLE_FILE_INFORMATION info {};
    if (handle == INVALID_HANDLE_VALUE) {
        const auto error = GetLastError();
        return WorkspaceNode(
            error == ERROR_FILE_NOT_FOUND || error == ERROR_PATH_NOT_FOUND || error == ERROR_DIRECTORY
                ? NodeKind::Missing
                : NodeKind::Error);
    }
    auto guard = qScopeGuard([handle] { CloseHandle(handle); });
    if (!diskInfo(handle, info) || finalName(handle).isEmpty()) {
        return WorkspaceNode(NodeKind::Error);
    }
    if (info.dwFileAttributes & FILE_ATTRIBUTE_REPARSE_POINT) {
        return WorkspaceNode(NodeKind::Excluded);
    }
    if (!(info.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY)) {
        return WorkspaceNode(NodeKind::Missing);
    }
    guard.dismiss();
    return WorkspaceNode(NodeKind::Directory, reinterpret_cast<qintptr>(handle));
}

void WorkspaceNode::exactChildren(
    std::span<ExactChildLookup> children,
    const std::function<bool()>&,
    bool directoriesOnly,
    ListedChild*) const
{
    // child validates the normalized handle name on Windows.
    for (auto& lookup : children) {
        lookup.result.emplace(openChild(lookup.name, {}, true, directoriesOnly));
    }
}

WorkspaceNode WorkspaceNode::openChild(
    const QString& component,
    const ChildFilter& accept,
    bool,
    bool directoryOnly,
    ScanHandles* handles) const
{
    if (nodeKind != NodeKind::Directory || !validComponent(component)) {
        return WorkspaceNode(NodeKind::Error);
    }
    HANDLE handle = nullptr;
    const HANDLE directory = reinterpret_cast<HANDLE>(native);
    const bool ruleFile = component == ".gitignore" || component == ".ignore";
    HANDLE metadata = nullptr;
    const auto closeMetadata = qScopeGuard([&] {
        if (metadata) {
            CloseHandle(metadata);
        }
    });
    BY_HANDLE_FILE_INFORMATION observed {};
    NodeKind kind = NodeKind::Unknown;
    if (accept || directoryOnly) {
        const auto status =
            openRelative(directory, component, 0, metadata, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, 0);
        if (status < 0) {
            const ULONG error = RtlNtStatusToDosError(status);
            return WorkspaceNode(
                error == ERROR_FILE_NOT_FOUND || error == ERROR_PATH_NOT_FOUND ? NodeKind::Missing
                    : directoryOnly                                            ? NodeKind::Error
                                                                               : NodeKind::Unknown);
        }
        if (!diskInfo(metadata, observed)) {
            return WorkspaceNode(NodeKind::Error);
        }
        if (const auto failure = nameError(directory, metadata, component)) {
            return WorkspaceNode(*failure);
        }
        kind = entryKind(observed.dwFileAttributes, ruleFile);
        if (kind == NodeKind::Excluded || (accept && !accept(kind))) {
            return WorkspaceNode(NodeKind::Excluded);
        }
        if (directoryOnly && kind != NodeKind::Directory) {
            return WorkspaceNode(NodeKind::Missing);
        }
    }
    NTSTATUS status = directoryOnly
        ? openRelative(directory, component, FILE_DIRECTORY_FILE, handle, FILE_SHARE_READ, FILE_TRAVERSE)
        : openRelative(directory, component, 0, handle);
    if (status < 0 && RtlNtStatusToDosError(status) == ERROR_ACCESS_DENIED) {
        status = openRelative(directory, component, FILE_DIRECTORY_FILE, handle, FILE_SHARE_READ, FILE_TRAVERSE);
    }
    if (status < 0) {
        const ULONG error = RtlNtStatusToDosError(status);
        if (error == ERROR_FILE_NOT_FOUND || error == ERROR_PATH_NOT_FOUND) {
            return WorkspaceNode(NodeKind::Missing);
        }
        // A writer may deny the data handle. Check the spelling with an attributes-only
        // handle so a busy .Ignore does not look like an unreadable .ignore.
        if (ruleFile &&
            openRelative(directory, component, 0, handle, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, 0) >=
                0)
        {
            const auto failure = nameError(directory, handle, component);
            CloseHandle(handle);
            return WorkspaceNode(failure.value_or(NodeKind::Error));
        }
        return WorkspaceNode(NodeKind::Error);
    }
    auto closeHandle = qScopeGuard([handle] { CloseHandle(handle); });
    BY_HANDLE_FILE_INFORMATION info {};
    if (!diskInfo(handle, info, accept || directoryOnly)) {
        return WorkspaceNode(NodeKind::Error);
    }
    if (const auto failure = nameError(directory, handle, component, handles)) {
        return WorkspaceNode(*failure);
    }
    const auto openedKind = entryKind(info.dwFileAttributes, ruleFile);
    if ((accept || directoryOnly) &&
        (kind != openedKind || info.dwVolumeSerialNumber != observed.dwVolumeSerialNumber ||
         info.nFileIndexHigh != observed.nFileIndexHigh || info.nFileIndexLow != observed.nFileIndexLow))
    {
        return WorkspaceNode(NodeKind::Error);
    }
    if (openedKind == NodeKind::Excluded) {
        return WorkspaceNode(NodeKind::Excluded);
    }
    closeHandle.dismiss();
    return WorkspaceNode(openedKind, reinterpret_cast<qintptr>(handle));
}

bool WorkspaceNode::list(const EntryVisitor& visit, bool*) const
{
    // Independent open file descriptions keep concurrent walks from sharing a cursor.
    HANDLE directory = nullptr;
    if (openRelative(
            reinterpret_cast<HANDLE>(native),
            {},
            FILE_DIRECTORY_FILE,
            directory,
            FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE) < 0)
    {
        return false;
    }
    const auto guard = qScopeGuard([directory]() { CloseHandle(directory); });
    FILE_INFO_BY_HANDLE_CLASS operation = FileIdBothDirectoryRestartInfo;
    alignas(FILE_ID_BOTH_DIR_INFO) std::array<std::byte, 8192> buffer;
    while (GetFileInformationByHandleEx(directory, operation, buffer.data(), sizeof(buffer))) {
        operation = FileIdBothDirectoryInfo;
        size_t offset = 0;
        for (;;) {
            const void* address = buffer.data() + offset;
            const auto* entry = static_cast<const FILE_ID_BOTH_DIR_INFO*>(address);
            const auto length = static_cast<qsizetype>(entry->FileNameLength / sizeof(WCHAR));
            const QString name = QStringView(entry->FileName, length).toString();
            if (!visit(name, entryKind(entry->FileAttributes, false))) {
                return true;
            }
            if (!entry->NextEntryOffset) {
                break;
            }
            offset += entry->NextEntryOffset;
        }
    }
    return GetLastError() == ERROR_NO_MORE_FILES;
}

std::optional<FileStamp> WorkspaceNode::stamp() const
{
    const HANDLE handle = reinterpret_cast<HANDLE>(native);
    BY_HANDLE_FILE_INFORMATION info {};
    FILE_BASIC_INFO times {};
    if (!GetFileInformationByHandle(handle, &info) ||
        !GetFileInformationByHandleEx(handle, FileBasicInfo, &times, sizeof(times)))
    {
        return std::nullopt;
    }
    const quint64 id = (quint64 { info.nFileIndexHigh } << 32) | info.nFileIndexLow;
    const quint64 bytes = (quint64 { info.nFileSizeHigh } << 32) | info.nFileSizeLow;
    return FileStamp { info.dwVolumeSerialNumber,
                       id,
                       static_cast<qint64>(bytes),
                       times.LastWriteTime.QuadPart,
                       times.ChangeTime.QuadPart,
                       0,
                       0 };
}

std::optional<DirectoryIdentity> WorkspaceNode::directoryIdentity() const
{
    if (kind() != NodeKind::Directory) {
        return std::nullopt;
    }
    const HANDLE handle = reinterpret_cast<HANDLE>(native);
    FILE_ID_INFO fileId {};
    if (GetFileInformationByHandleEx(handle, FileIdInfo, &fileId, sizeof(fileId))) {
        std::array<quint64, 2> identifier {};
        std::memcpy(identifier.data(), fileId.FileId.Identifier, sizeof(identifier));
        return DirectoryIdentity { fileId.VolumeSerialNumber, identifier[0], identifier[1] };
    }
    BY_HANDLE_FILE_INFORMATION info {};
    if (!diskInfo(handle, info)) {
        return std::nullopt;
    }
    return DirectoryIdentity { info.dwVolumeSerialNumber,
                               (quint64 { info.nFileIndexHigh } << 32) | info.nFileIndexLow };
}

std::optional<FileStamp> WorkspaceNode::entryStamp(const WorkspaceNode&, const QString&) const
{
    // The selected handle denies delete sharing until the read completes.
    return stamp();
}

qsizetype WorkspaceNode::read(char* buffer, qsizetype size) const
{
    DWORD count = 0;
    return ReadFile(reinterpret_cast<HANDLE>(native), buffer, static_cast<DWORD>(size), &count, nullptr)
        ? static_cast<qsizetype>(count)
        : -1;
}

} // namespace treemcp
