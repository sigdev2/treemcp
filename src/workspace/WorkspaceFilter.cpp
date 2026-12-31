#include "WorkspaceFilter.hpp"

#include "Workspace.hpp"

namespace treemcp {
namespace {

QString componentPattern(const QString& part)
{
    using Regex = QRegularExpression;
    if (part.count('*') < 2) {
        return Regex::wildcardToRegularExpression(part);
    }
    // Let Qt translate character classes and Unicode wildcards. Its star
    // pattern excludes path separators, which cannot occur in a component.
    constexpr auto unanchored = Regex::UnanchoredWildcardConversion;
    static const auto star = [] {
        auto translated = Regex::wildcardToRegularExpression(QStringLiteral("*"), Regex::UnanchoredWildcardConversion);
        // Newer Qt wraps the entire glob in a dot-all group. Split on the
        // star inside that group and keep the original outer group intact.
        if (translated.startsWith("(?s:") && translated.endsWith(')')) {
            translated = translated.sliced(4, translated.size() - 5);
        }
        return translated;
    }();
    const auto segments = Regex::wildcardToRegularExpression(part, unanchored).split(star);
    auto pattern = segments.first();
    // Between two stars the earliest match leaves the largest possible
    // suffix. Commit to it to avoid backtracking over earlier partitions.
    for (qsizetype i = 1; i + 1 < segments.size(); ++i) {
        if (!segments.at(i).isEmpty()) {
            pattern += "(?>" + star + "?" + segments.at(i) + ")";
        }
    }
    if (segments.size() > 1) {
        pattern += star + segments.last();
    }
    return Regex::anchoredPattern(pattern);
}

} // namespace

std::optional<WorkspaceGlob> WorkspaceGlob::compile(QString pattern)
{
    if (pattern.size() > 512 || pattern.contains('\\') || pattern.contains(QChar::Null)) {
        return std::nullopt;
    }
    WorkspaceGlob glob;
    glob.directoriesOnly = pattern.endsWith('/');
    if (glob.directoriesOnly) {
        pattern.chop(1);
    }
    glob.basename = !pattern.contains('/');
    if (pattern.startsWith('/')) {
        pattern.remove(0, 1);
    }
    // A trailing /** selects descendants and leaves the parent eligible for traversal.
    if (pattern.endsWith("/**")) {
        pattern += QStringLiteral("/*");
    }
    for (const QString& part : pattern.split('/')) {
        if (part.isEmpty() || part == "." || part == "..") {
            return std::nullopt;
        }
        if (part == "**") {
            glob.components.append(QRegularExpression {});
        } else {
            QRegularExpression expression(componentPattern(part));
            if (!expression.isValid()) {
                return std::nullopt;
            }
            glob.components.append(expression);
        }
    }
    return glob;
}

std::optional<bool> WorkspaceGlob::matches(const QStringList& parts, bool directory) const
{
    if (directoriesOnly && !directory) {
        return false;
    }
    qsizetype path = basename ? parts.size() - 1 : 0;
    qsizetype pattern = 0;
    qsizetype star = -1;
    qsizetype consumed = path;
    while (path < parts.size()) {
        if (pattern < components.size() && components.at(pattern).pattern().isEmpty()) {
            star = pattern++;
            consumed = path;
            continue;
        }
        if (pattern < components.size()) {
            const auto result = components.at(pattern).match(parts.at(path));
            if (!result.isValid()) {
                return std::nullopt;
            }
            if (result.hasMatch()) {
                ++path;
                ++pattern;
                continue;
            }
        }
        if (star >= 0) {
            pattern = star + 1;
            path = ++consumed;
        } else {
            return false;
        }
    }
    while (pattern < components.size() && components.at(pattern).pattern().isEmpty()) {
        ++pattern;
    }
    return pattern == components.size();
}

QString IgnoreRules::extend(
    const WorkspaceNode& directory,
    qsizetype baseOffset,
    const std::function<bool()>& stop,
    ListedChild* hint)
{
    ExactChildLookup files[] { { QStringLiteral(".gitignore") }, { QStringLiteral(".ignore") } };
    if (stop && stop()) {
        return {};
    }
    directory.exactChildren(files, stop, false, hint);
    for (const auto& file : files) {
        if (stop && stop()) {
            break;
        }
        const QString error = readFile(directory, file.name, *file.result, baseOffset, stop);
        if (!error.isEmpty()) {
            return error;
        }
    }
    return {};
}

QString IgnoreRules::readFile(
    const WorkspaceNode& directory,
    const QString& name,
    const WorkspaceNode& file,
    qsizetype baseOffset,
    const std::function<bool()>& stop)
{
    if (file.kind() == NodeKind::Missing) {
        return {};
    }
    if (file.kind() == NodeKind::Exhausted) {
        return descriptorLimitMessage();
    }
    if (file.kind() != NodeKind::File) {
        return QStringLiteral("Cannot open regular %1").arg(name);
    }
    const auto read = readText(directory, name, file, 64 * 1024, stop);
    const auto* bytes = std::get_if<QByteArray>(&read);
    if (!bytes) {
        return QStringLiteral("Cannot read bounded UTF-8 %1").arg(name);
    }
    QByteArrayView remaining(*bytes);
    if (remaining.startsWith("\xef\xbb\xbf")) {
        remaining = remaining.sliced(3);
    }
    while (!remaining.empty()) {
        if (stop && stop()) {
            return {};
        }
        const auto lf = remaining.indexOf('\n');
        auto line = lf < 0 ? remaining : remaining.first(lf);
        remaining = remaining.sliced(lf < 0 ? remaining.size() : lf + 1);
        if (line.endsWith('\r')) {
            line.chop(1);
        }
        if (line.startsWith('#')) {
            continue;
        }
        // A quoted space is significant even if more unquoted spaces follow.
        qsizetype length = 0;
        for (qsizetype i = 0; i < line.size(); ++i) {
            if (line[i] != ' ') {
                if (line[i] == '\\' && i + 1 < line.size()) {
                    ++i;
                }
                length = i + 1;
            }
        }
        line = line.first(length);
        if (line.empty()) {
            continue;
        }
        if (line.size() > 512) {
            return QStringLiteral("%1 pattern exceeds 512 bytes").arg(name);
        }
        const bool exclude = !line.startsWith('!');
        if (!exclude) {
            line = line.sliced(1);
        }
        IgnorePattern pattern(line);
        if (!pattern.isValid()) {
            continue;
        }
        if (rules.size() >= 256) {
            return QStringLiteral("Active ignore rule limit exceeded in %1").arg(name);
        }
        rules.append({ std::move(pattern), baseOffset, exclude });
    }
    return {};
}

QByteArrayView pathBasename(QByteArrayView path)
{
    // Qt 6.12.1 can read one byte from a non-null empty view in lastIndexOf(char).
    return path.isEmpty() ? path : path.sliced(path.lastIndexOf('/') + 1);
}

bool IgnoreRules::excludes(QByteArrayView path, bool directory, const std::function<bool()>& stop) const
{
    const auto basename = pathBasename(path);
    for (auto it = rules.crbegin(); it != rules.crend(); ++it) {
        if (stop && stop()) {
            return false;
        }
        if (it->pattern.matches(path.sliced(it->baseOffset), basename, directory, stop)) {
            return it->exclude;
        }
    }
    return false;
}

} // namespace treemcp
