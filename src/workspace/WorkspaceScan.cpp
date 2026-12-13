#include "SearchProfile.hpp"
#include "Workspace.hpp"
#include "WorkspaceFilter.hpp"

#include <map>
#include <QSet>

namespace treemcp {
namespace {

struct Selection {
    std::map<QString, Selection> children;
    bool all = false;
};

class Scan {
public:
    Scan(
        const Workspace& searchWorkspace,
        const FileScope& selection,
        const FileVisitor& onSource,
        const ScanDiagnostic& onError,
        const ScanOptions& limits) :
            workspace(searchWorkspace),
            scope(selection),
            visit(onSource),
            report(onError),
            options(limits)
    {
    }

    QString run()
    {
        if (scope.singleFile && scope.paths.size() != 1) {
            return QStringLiteral("Expected one relative workspace file path");
        }
        Selection selection;
        for (const auto& path : scope.paths) {
            if (!validSelector(path) || (scope.singleFile && path == ".")) {
                return QStringLiteral("Expected a relative workspace path");
            }
            Selection* current = &selection;
            if (path != ".") {
                for (const auto& part : path.split('/')) {
                    current = &current->children[part];
                }
            }
            current->all = true;
        }
        globs = options.globs;
        PreparedGlobs local;
        if (!globs) {
            const auto error = local.prepare(scope.include, scope.exclude);
            if (!error.isEmpty()) {
                return error;
            }
            globs = &local;
        }
        if (!options.stop || !options.stop()) {
            walk(workspace.root, {}, selection, {});
        }
        return {};
    }

private:
    const Workspace& workspace;
    const FileScope& scope;
    const FileVisitor& visit;
    const ScanDiagnostic& report;
    const ScanOptions& options;
    const PreparedGlobs* globs = nullptr;
    int entries = 0;
    int files = 0;
    bool stopped = false;

    void walk(
        const std::shared_ptr<const WorkspaceNode>& directory,
        const QStringList& prefix,
        const Selection& selection,
        IgnoreRules rules)
    {
        const QString directoryPath = prefix.isEmpty() ? QStringLiteral(".") : prefix.join('/');
        const auto baseOffset = prefix.isEmpty() ? 0 : directoryPath.toUtf8().size() + 1;
        SearchProfile::Timer ignoreRead(SearchProfile::Phase::IgnoreRead);
        const QString error = rules.extend(*directory, baseOffset, options.stop);
        ignoreRead.finish();
        if (!error.isEmpty()) {
            report(directoryPath, error, ScanFailure::Scope);
            return;
        }
        if (!selection.all && selection.children.size() == 1) {
            if (options.stop && options.stop()) {
                stopped = true;
                return;
            }
            const auto& [name, child] = *selection.children.begin();
            auto parts = prefix;
            parts.append(name);
            if (process(directory, parts, child, rules, std::nullopt, true)) {
                return;
            }
            // Resolve an ambiguous direct lookup using the same bounded traversal as sibling selectors.
        }
        QSet<QString> found;
        bool reportedName = false;
        SearchProfile::Timer list(SearchProfile::Phase::List);
        const bool listed = directory->list([&](const QString& name, NodeKind kind) {
            const SearchProfile::Timer visitor(SearchProfile::Phase::ListVisitor);
            if (options.stop && options.stop()) {
                stopped = true;
                return false;
            }
            SearchProfile::count(SearchProfile::Phase::DirectoryEntries);
            if (++entries > MAX_DIRECTORY_ENTRIES) {
                report(directoryPath, QStringLiteral("Directory entry limit exceeded"), ScanFailure::Scope);
                stopped = true;
                return false;
            }
            const auto explicitChild = selection.children.find(name);
            if (!selection.all && explicitChild == selection.children.end()) {
                return true;
            }
            if (explicitChild != selection.children.end()) {
                found.insert(name);
            }
            const bool visible = !name.startsWith('.');
            if (visible && !validComponent(name)) {
                SearchProfile::count(SearchProfile::Phase::InvalidNames);
                if (!reportedName && kind != NodeKind::Excluded) {
                    report(directoryPath, QStringLiteral("Skipped entries with unsupported names"), ScanFailure::Scope);
                    reportedName = true;
                }
            } else if (visible) {
                static const Selection ALL { {}, true };
                const Selection& child = selection.all ? ALL : explicitChild->second;
                QStringList parts = prefix;
                parts.append(name);
                process(directory, parts, child, rules, kind);
            }
            return !stopped && (selection.all || static_cast<size_t>(found.size()) < selection.children.size());
        });
        list.finish();
        if (!listed) {
            report(directoryPath, QStringLiteral("Cannot enumerate workspace directory"), ScanFailure::Scope);
        } else if (!stopped && !selection.all) {
            for (const auto& [name, child] : selection.children) {
                if (!found.contains(name)) {
                    report(
                        prefix.isEmpty() ? name : directoryPath + '/' + name,
                        QStringLiteral("Workspace path not found"),
                        ScanFailure::Scope);
                }
            }
        }
    }

    bool process(
        const std::shared_ptr<const WorkspaceNode>& parent,
        const QStringList& parts,
        const Selection& selection,
        const IgnoreRules& rules,
        std::optional<NodeKind> kind,
        bool direct = false)
    {
        const QString& name = parts.back();
        const bool ignoreDirectory = !scope.singleFile && workspace.ignoredDirectories.contains(name);
        const QString path = parts.join('/');
        const QByteArray pathBytes = path.toUtf8();
        bool globFailed = false;
        const auto matches = [&](const QList<WorkspaceGlob>& patterns, bool directory, bool onFailure) {
            for (const auto& glob : patterns) {
                const auto result = glob.matches(parts, directory);
                if (!result) {
                    if (!globFailed) {
                        report(
                            path,
                            QStringLiteral("Cannot match workspace glob"),
                            kind == NodeKind::File ? ScanFailure::File : ScanFailure::Scope);
                        globFailed = true;
                    }
                    return onFailure;
                }
                if (*result) {
                    return true;
                }
            }
            return false;
        };
        const auto excluded = [&](bool dir) {
            const SearchProfile::Timer filter(SearchProfile::Phase::Filter);
            return matches(globs->exclude, dir, true) || rules.excludes(pathBytes, dir, options.stop);
        };
        std::optional<bool> fileExcluded;
        std::optional<bool> directoryExcluded;
        const auto excludeFile = [&] {
            if (!fileExcluded) {
                fileExcluded = excluded(false);
            }
            return *fileExcluded;
        };
        const auto excludeDirectory = [&] {
            if (!directoryExcluded) {
                directoryExcluded = ignoreDirectory || excluded(true);
            }
            return *directoryExcluded;
        };
        const auto eligibleFile = [&] {
            const SearchProfile::Timer filter(SearchProfile::Phase::Filter);
            return (scope.extensions.isEmpty() ||
                    std::any_of(
                        scope.extensions.begin(),
                        scope.extensions.end(),
                        [&](const QString& suffix) { return name.endsWith(suffix); })) &&
                (globs->include.isEmpty() || matches(globs->include, false, false));
        };
        const auto shouldOpen = [&] {
            if (name.startsWith('.') || (kind == NodeKind::Directory && ignoreDirectory)) {
                return false;
            }
            if (parts.size() > MAX_PATH_DEPTH || pathBytes.size() > MAX_PATH_BYTES) {
                report(
                    path,
                    QStringLiteral("Workspace path limit exceeded"),
                    kind == NodeKind::File ? ScanFailure::File : ScanFailure::Scope);
                return false;
            }
            if (kind == NodeKind::Excluded) {
                return false;
            }
            const bool skip = kind == NodeKind::Directory ? excludeDirectory()
                : kind == NodeKind::File && selection.all ? !eligibleFile() || excludeFile()
                                                          : excludeDirectory() && excludeFile();
            stopped = options.stop && options.stop();
            return !stopped && !skip;
        };
        if (!direct && !shouldOpen()) {
            return true;
        }
        SearchProfile::Timer open(SearchProfile::Phase::Open);
        std::optional<SearchProfile::Timer> dataOpen;
        auto node = direct ? parent->child(
                                 name,
                                 [&](NodeKind observed) {
                                     open.finish();
                                     kind = observed;
                                     if (!shouldOpen()) {
                                         return false;
                                     }
                                     dataOpen.emplace(SearchProfile::Phase::Open);
                                     return true;
                                 })
                           : parent->child(name);
        open.finish();
        dataOpen.reset();
        if (direct && node.kind() == NodeKind::Unknown) {
            return false;
        }
        if (direct) {
            if (options.stop && options.stop()) {
                stopped = true;
                return true;
            }
            if (!kind && node.kind() == NodeKind::Missing) {
                report(path, QStringLiteral("Workspace path not found"), ScanFailure::Scope);
                return true;
            }
            if (name.startsWith('.') || (!kind && node.kind() != NodeKind::Excluded && !shouldOpen())) {
                return true;
            }
        }
        if (node.kind() == NodeKind::Directory) {
            if (!(scope.singleFile && selection.all) && !excludeDirectory()) {
                walk(std::make_shared<WorkspaceNode>(std::move(node)), parts, selection, rules);
            }
            return true;
        }
        if (node.kind() == NodeKind::Excluded) {
            return true;
        }
        if (node.kind() != NodeKind::File || !selection.all) {
            report(
                path,
                QStringLiteral("Cannot open selected workspace entry"),
                kind == NodeKind::File ? ScanFailure::File : ScanFailure::Scope);
            return true;
        }
        if (kind != NodeKind::File && (!eligibleFile() || excludeFile())) {
            return true;
        }
        if (files == options.maxFiles) {
            report(path, QStringLiteral("Workspace file limit exceeded"), ScanFailure::Scope);
            stopped = true;
            return true;
        }
        ++files;
        SearchProfile::count(SearchProfile::Phase::Selected);
        stopped = !visit(path, { parent, name, std::move(node) });
        return true;
    }
};

} // namespace

QString PreparedGlobs::prepare(const QStringList& filePatterns, const QStringList& exclusions)
{
    const auto prepare = [](const QStringList& patterns, QList<WorkspaceGlob>& output) {
        for (const auto& pattern : patterns) {
            auto glob = WorkspaceGlob::compile(pattern);
            if (!glob) {
                return false;
            }
            output.append(std::move(*glob));
        }
        return true;
    };
    PreparedGlobs prepared;
    for (const auto& pattern : filePatterns) {
        if (pattern.endsWith('/')) {
            return QStringLiteral("A directory-only include cannot select files. Use a descendant glob such as src/**");
        }
    }
    if (!prepare(filePatterns, prepared.include) || !prepare(exclusions, prepared.exclude)) {
        return QStringLiteral("Invalid workspace glob");
    }
    *this = std::move(prepared);
    return {};
}

QString scanWorkspace(
    const Workspace& workspace,
    const FileScope& scope,
    const FileVisitor& visit,
    const ScanDiagnostic& report,
    const ScanOptions& options)
{
    const SearchProfile::Timer scan(SearchProfile::Phase::Scan);
    return Scan(workspace, scope, visit, report, options).run();
}

SourceRead SelectedFile::read(const std::function<bool()>& stop) &&
{
    const SearchProfile::Timer read(SearchProfile::Phase::Read);
    const WorkspaceNode opened = std::move(node);
    return readText(*parent, name, opened, MAX_FILE_BYTES, stop);
}

SourceRead readWorkspaceFile(const Workspace& workspace, const QString& path, const std::function<bool()>& stop)
{
    SourceRead result = QStringLiteral("Expected an eligible regular UTF-8 workspace file");
    const FileScope scope { { path }, {}, {}, {}, true };
    const QString error = scanWorkspace(
        workspace,
        scope,
        [&](const QString&, SelectedFile file) {
            auto read = std::move(file).read(stop);
            if (!std::holds_alternative<BinaryFile>(read)) {
                result = std::move(read);
            }
            return false;
        },
        [&](const QString&, const QString& diagnostic, ScanFailure) { result = diagnostic; },
        { 10000, stop });
    if (!error.isEmpty()) {
        return error;
    }
    return result;
}

} // namespace treemcp
