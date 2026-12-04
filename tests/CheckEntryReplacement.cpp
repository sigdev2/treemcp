#include "Workspace.hpp"

#include <cstdio>
#include <QDir>
#include <QFile>
#include <QTemporaryDir>

int main()
{
    QTemporaryDir temp;
    const QString name = QStringLiteral("selected.py");
    const QString path = temp.filePath(name);
    QFile original(path);
    if (!temp.isValid() || !original.open(QIODevice::WriteOnly) || original.write("original") != 8) {
        return 1;
    }
    original.close();
    const treemcp::Workspace workspace { treemcp::WorkspaceNode::openRoot(temp.path()), {} };
    bool replaced = false;
    const bool listed = workspace.root->list([&](const QString& entry, treemcp::NodeKind hint) {
        if (entry != name) {
            return true;
        }
        // Hold the real directory stream open while the listed regular file changes type.
        replaced = hint == treemcp::NodeKind::File && QFile::rename(path, temp.filePath("saved.txt")) &&
            QDir().mkdir(path) && workspace.root->child(entry).kind() == treemcp::NodeKind::Directory;
        return false;
    });
    if (!listed || !replaced || !std::holds_alternative<QString>(treemcp::readWorkspaceFile(workspace, name, {}))) {
        return 1;
    }
    if (!QDir().rmdir(path) || !QFile::rename(temp.filePath("saved.txt"), path)) {
        return 1;
    }
    QFile replacement(temp.filePath("replacement.txt"));
    if (!replacement.open(QIODevice::WriteOnly) || replacement.write("changed") != 7) {
        return 1;
    }
    replacement.close();
    replaced = false;
    const auto opened = workspace.root->child(name, [&](treemcp::NodeKind kind) {
        replaced = kind == treemcp::NodeKind::File && QFile::rename(path, temp.filePath("saved.txt")) &&
            replacement.rename(path);
        return replaced;
    });
    if (!replaced || opened.kind() != treemcp::NodeKind::Error) {
        return 1;
    }
    std::puts(
        "Rejected a changed entry type after enumeration and a changed file identity after direct inspection");
    return 0;
}
