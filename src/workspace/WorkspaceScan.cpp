#include "SearchProfile.hpp"
#include "Workspace.hpp"
#include "WorkspaceFilter.hpp"

#include <algorithm>
#include <array>
#include <map>
#include <QScopedValueRollback>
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
            const auto error = local.prepare(scope.include, scope.exclude, options.stop);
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
    ScanHandles handles;
    const PreparedGlobs* globs = nullptr;
    int entries = 0;
    int files = 0;
    bool stopped = false;

    using Directory = std::shared_ptr<const WorkspaceNode>;
    std::array<DirectoryIdentity, MAX_PATH_DEPTH> lineage {};

    static bool bufferDirectory(qsizetype depth)
    {
#ifdef Q_OS_WIN
        Q_UNUSED(depth)
        return false; // Windows handles also prevent renames during descent.
#else
        return depth >= 2;
#endif
    }

    Directory reopen(const QStringList& prefix)
    {
        auto current = workspace.root;
        for (qsizetype i = 0; i < prefix.size(); ++i) {
            if (options.stop && options.stop()) {
                stopped = true;
                return {};
            }
            auto next = current->exactDirectory(prefix.at(i), options.stop);
            if (next.directoryIdentity() != lineage[static_cast<size_t>(i)]) {
                report(
                    prefix.join('/'),
                    next.kind() == NodeKind::Exhausted
                        ? descriptorLimitMessage()
                        : QStringLiteral("Cannot verify workspace directory after descent"),
                    ScanFailure::Scope);
                return {};
            }
            current = std::make_shared<WorkspaceNode>(std::move(next));
        }
        return current;
    }

    void walk(Directory directory, const QStringList& prefix, const Selection& selection, IgnoreRules rules)
    {
#ifdef Q_OS_WIN
        // Only siblings opened relative to this pinned directory share its normalized name.
        const QScopedValueRollback<QString> restore(handles.parentPrefix, {});
#endif
        const QString directoryPath = prefix.isEmpty() ? QStringLiteral(".") : prefix.join('/');
        const auto baseOffset = prefix.isEmpty() ? 0 : directoryPath.toUtf8().size() + 1;
        const bool single = !selection.all && selection.children.size() == 1;
        ListedChild hint;
        if (single) {
            hint.name = selection.children.begin()->first;
        }
        SearchProfile::Timer ignoreRead(SearchProfile::Phase::IgnoreRead);
        const QString error = rules.extend(*directory, baseOffset, options.stop, single ? &hint : nullptr);
        ignoreRead.finish();
        if (!error.isEmpty()) {
            report(directoryPath, error, ScanFailure::Scope);
            return;
        }
        if (single) {
            if (options.stop && options.stop()) {
                stopped = true;
                return;
            }
            const auto& [name, child] = *selection.children.begin();
            auto parts = prefix;
            parts.append(name);
            // An ignore-file fallback may already have seen the exact spelling.
            // Apply the rules before opening it, just as for a normal listing.
            if (process(directory, parts, child, rules, hint.kind, !hint.kind)) {
                return;
            }
            // Resolve an ambiguous direct lookup using the same bounded traversal as sibling selectors.
        }
        QSet<QString> found;
        bool reportedName = false;
        QStringList parts = prefix;
        parts.append(QString {});
        const bool buffered = options.ordered || bufferDirectory(prefix.size());
        QList<std::pair<QString, NodeKind>> pending;
        const auto select = [&](const QString& name, NodeKind kind) {
            const auto explicitChild = selection.children.find(name);
            if (explicitChild != selection.children.end()) {
                found.insert(name);
            }
            if (!validComponent(name)) {
                SearchProfile::count(SearchProfile::Phase::InvalidNames);
                if (!reportedName && kind != NodeKind::Excluded) {
                    report(directoryPath, QStringLiteral("Skipped entries with unsupported names"), ScanFailure::Scope);
                    reportedName = true;
                }
            } else {
                if (!directory && !(directory = reopen(prefix))) {
                    return false;
                }
                static const Selection ALL { {}, true };
                const Selection& child = selection.all ? ALL : explicitChild->second;
                parts.last() = name;
                process(directory, parts, child, rules, kind);
            }
            return !stopped && (selection.all || static_cast<size_t>(found.size()) < selection.children.size());
        };
        // Stream shallow directories. Deeper down, close the iterator before
        // descent and charge all buffered names to the same scan-wide limit.
        bool limit = false;
        bool exhausted = false;
        SearchProfile::Timer list(SearchProfile::Phase::List);
        const bool listed = directory->list(
            [&](const QString& name, NodeKind kind) {
                const SearchProfile::Timer visitor(SearchProfile::Phase::ListVisitor);
                if (options.stop && options.stop()) {
                    stopped = true;
                    return false;
                }
                SearchProfile::count(SearchProfile::Phase::DirectoryEntries);
                if (++entries > MAX_DIRECTORY_ENTRIES) {
                    limit = true;
                    return false;
                }
                if (!selection.all && !selection.children.contains(name)) {
                    return true;
                }
                if (name.startsWith('.')) {
                    if (!selection.all) {
                        found.insert(name);
                    }
                    return true;
                }
                if (!buffered) {
                    return select(name, kind);
                }
                pending.append({ name, kind });
                return selection.all || static_cast<size_t>(pending.size() + found.size()) < selection.children.size();
            },
            &exhausted);
        list.finish();
        if (stopped || (options.stop && options.stop())) {
            stopped = true;
            return;
        }
        if (options.ordered) {
            // Do not choose a filesystem-dependent prefix of an oversized directory.
            if (limit) {
                pending.clear();
            }
            std::sort(pending.begin(), pending.end(), [](const auto& a, const auto& b) { return a.first < b.first; });
        }
        for (const auto& [name, kind] : std::as_const(pending)) {
            if (stopped || (options.stop && options.stop())) {
                stopped = true;
                return;
            }
            if (!select(name, kind)) {
                return;
            }
        }
        if (limit && !stopped) {
            report(directoryPath, QStringLiteral("Directory entry limit exceeded"), ScanFailure::Scope);
            stopped = true;
        }
        if (!listed) {
            report(
                directoryPath,
                exhausted ? descriptorLimitMessage() : QStringLiteral("Cannot enumerate workspace directory"),
                ScanFailure::Scope);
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

    // Reuse the same exclusion decisions before and after opening an entry.
    // An unknown kind may need both decisions, a known file usually needs only one.
    struct EntryFilter {
        Scan& scan;
        const QStringList& parts;
        const IgnoreRules& rules;
        std::optional<NodeKind> kind;
        const QString& name = parts.back();
        const QString path = parts.join('/');
        const QByteArray pathBytes = path.toUtf8();
        const bool ignoreDirectory = !scan.scope.singleFile && scan.workspace.ignoredDirectories.contains(name);
        bool globFailed = false;
        std::optional<bool> fileExcluded {};
        std::optional<bool> directoryExcluded {};

        ScanFailure failure() const
        {
            return kind == NodeKind::File ? ScanFailure::File : ScanFailure::Scope;
        }

        bool matches(const QList<WorkspaceGlob>& patterns, bool directory, bool onFailure)
        {
            for (const auto& glob : patterns) {
                if (scan.options.stop && scan.options.stop()) {
                    scan.stopped = true;
                    return onFailure;
                }
                const auto result = glob.matches(parts, directory);
                if (!result) {
                    if (!globFailed) {
                        scan.report(path, QStringLiteral("Cannot match workspace glob"), failure());
                        globFailed = true;
                    }
                    return onFailure;
                }
                if (*result) {
                    return true;
                }
            }
            return false;
        }

        bool excluded(bool directory)
        {
            auto& cached = directory ? directoryExcluded : fileExcluded;
            if (!cached) {
                const SearchProfile::Timer filter(SearchProfile::Phase::Filter);
                cached = (directory && ignoreDirectory) || matches(scan.globs->exclude, directory, true) ||
                    rules.excludes(pathBytes, directory, scan.options.stop);
            }
            return *cached;
        }

        bool eligibleFile()
        {
            const SearchProfile::Timer filter(SearchProfile::Phase::Filter);
            const auto& extensions = scan.scope.extensions;
            const auto& include = scan.globs->include;
            return (extensions.isEmpty() ||
                    std::any_of(
                        extensions.begin(),
                        extensions.end(),
                        [&](const QString& suffix) { return name.endsWith(suffix); })) &&
                (include.isEmpty() || matches(include, false, false));
        }

        bool shouldOpen(const Selection& selection)
        {
            if (kind == NodeKind::Excluded || name.startsWith('.') || (kind == NodeKind::Directory && ignoreDirectory))
            {
                return false;
            }
            bool skip;
            if (kind == NodeKind::Directory) {
                skip = excluded(true);
            } else if (kind == NodeKind::File && selection.all) {
                skip = !eligibleFile() || excluded(false);
            } else {
                skip = excluded(true) && excluded(false);
            }
            scan.stopped = scan.stopped || (scan.options.stop && scan.options.stop());
            if (scan.stopped || skip) {
                return false;
            }
            if (parts.size() > MAX_PATH_DEPTH || pathBytes.size() > MAX_PATH_BYTES) {
                scan.report(path, QStringLiteral("Workspace path limit exceeded"), failure());
                return false;
            }
            return true;
        }
    };

    bool process(
        Directory& parent,
        const QStringList& parts,
        const Selection& selection,
        const IgnoreRules& rules,
        std::optional<NodeKind> kind,
        bool direct = false)
    {
        EntryFilter entry { *this, parts, rules, kind };
        if (!direct && !entry.shouldOpen(selection)) {
            return true;
        }
        SearchProfile::Timer open(SearchProfile::Phase::Open);
        std::optional<SearchProfile::Timer> dataOpen;
        auto node = direct ? parent->child(
                                 entry.name,
                                 [&](NodeKind observed) {
                                     open.finish();
                                     entry.kind = observed;
                                     if (!entry.shouldOpen(selection)) {
                                         return false;
                                     }
                                     dataOpen.emplace(SearchProfile::Phase::Open);
                                     return true;
                                 })
                           : parent->child(entry.name, &handles);
        open.finish();
        dataOpen.reset();
        if (direct) {
            if (node.kind() == NodeKind::Unknown) {
                return false;
            }
            if (options.stop && options.stop()) {
                stopped = true;
                return true;
            }
            if (!entry.kind && node.kind() == NodeKind::Missing) {
                report(entry.path, QStringLiteral("Workspace path not found"), ScanFailure::Scope);
                return true;
            }
            if (entry.name.startsWith('.') ||
                (!entry.kind && node.kind() != NodeKind::Excluded && !entry.shouldOpen(selection)))
            {
                return true;
            }
        }
        visitOpened(parent, entry, selection, std::move(node), direct);
        return true;
    }

    void visitOpened(
        Directory& parent,
        EntryFilter& entry,
        const Selection& selection,
        WorkspaceNode&& node,
        [[maybe_unused]] bool direct)
    {
        if (node.kind() == NodeKind::Directory) {
            if ((scope.singleFile && selection.all) || entry.excluded(true)) {
                return;
            }
#ifndef Q_OS_WIN
            const auto identity = node.directoryIdentity();
            if (!identity) {
                report(entry.path, QStringLiteral("Cannot verify workspace directory"), ScanFailure::Scope);
                return;
            }
            lineage[static_cast<size_t>(entry.parts.size() - 1)] = *identity;
            if (direct || bufferDirectory(entry.parts.size() - 1)) {
                parent.reset();
            }
#endif
            walk(std::make_shared<WorkspaceNode>(std::move(node)), entry.parts, selection, entry.rules);
            return;
        }
        if (node.kind() == NodeKind::Excluded) {
            return;
        }
        if (node.kind() != NodeKind::File || !selection.all) {
            report(
                entry.path,
                node.kind() == NodeKind::Exhausted ? descriptorLimitMessage()
                                                   : QStringLiteral("Cannot open selected workspace entry"),
                entry.failure());
            return;
        }
        if (entry.kind != NodeKind::File && (!entry.eligibleFile() || entry.excluded(false))) {
            return;
        }
        if (files == options.maxFiles) {
            report(entry.path, QStringLiteral("Workspace file limit exceeded"), ScanFailure::FileLimit);
            stopped = true;
            return;
        }
        ++files;
        SearchProfile::count(SearchProfile::Phase::Selected);
        stopped = !visit(entry.path, { parent, entry.name, std::move(node), workspace.maxFileBytes });
    }
};

} // namespace

QString PreparedGlobs::prepare(
    const QStringList& filePatterns,
    const QStringList& exclusions,
    const std::function<bool()>& stop)
{
    const auto prepare = [&](const QStringList& patterns, QList<WorkspaceGlob>& output) {
        QSet<QString> seen;
        for (const auto& pattern : patterns) {
            if (stop && stop()) {
                return true;
            }
            if (seen.contains(pattern)) {
                continue;
            }
            seen.insert(pattern);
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
    return readText(*parent, name, opened, maxFileBytes, stop);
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
            if (const auto* binary = std::get_if<BinaryFile>(&read)) {
                result = *binary == BinaryFile::ContainsNul ? QStringLiteral("Workspace file contains NUL")
                                                            : QStringLiteral("Workspace file contains invalid UTF-8");
            } else {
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
