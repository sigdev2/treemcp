#include "ModulePaths.hpp"

#include "LanguageRegistry.hpp"

#include <QDir>

#include <utility>

namespace treemcp::ModulePaths {

bool scriptLanguage(const QString& language)
{
    return language == "javascript" || language == "typescript" || language == "tsx";
}

bool explicitScriptExtension(const QString& path)
{
    for (const auto& grammar : LanguageRegistry::getLanguages()) {
        if (scriptLanguage(grammar.id)) {
            for (const auto& extension : grammar.extensions) {
                if (path.endsWith(extension)) {
                    return true;
                }
            }
        }
    }
    return false;
}

QString directory(const QString& path)
{
    return path.left(path.lastIndexOf('/') + 1);
}

QString directoryKey(const QString& path)
{
    const auto slash = path.lastIndexOf('/');
    return slash < 0 ? QStringLiteral(".") : path.left(slash);
}

QString stem(QString path)
{
    if (path.lastIndexOf('.') > path.lastIndexOf('/')) {
        path.truncate(path.lastIndexOf('.'));
    }
    return path;
}

QString pythonModuleKey(const QString& file)
{
    auto path = stem(file);
    if (path.endsWith("/__init__")) {
        path.chop(9);
    }
    return path;
}

QString phpName(QString path)
{
    if (path.startsWith('\\')) {
        path.remove(0, 1);
    }
    return path.replace('\\', '.');
}

// PHP function and class names fold ASCII only. Keep original spelling for evidence.
QString phpKey(QString name)
{
    for (auto& ch : name) {
        if (ch >= 'A' && ch <= 'Z') {
            ch = ch.toLower();
        }
    }
    return name;
}

QString pythonName(QString spelling)
{
    // Only dotted_name and relative_import nodes reach here. Keep leading
    // dots and identifier bytes, dropping layout and explicit line joins.
    return spelling.removeIf([](QChar c) { return c.isSpace() || c == '\\'; });
}

QString pythonPath(QString dottedName)
{
    return dottedName.replace('.', '/');
}

std::optional<QString> pythonModule(const QString& file, QString path)
{
    if (!path.startsWith('.')) {
        return pythonPath(std::move(path));
    }
    auto base = directory(file);
    qsizetype dots = 1;
    while (dots < path.size() && path.at(dots) == '.') {
        if (base.isEmpty()) {
            return std::nullopt;
        }
        base.chop(1);
        base = directory(base);
        ++dots;
    }
    if (dots == path.size()) {
        return base.isEmpty() ? base : base.chopped(1);
    }
    return base + pythonPath(path.sliced(dots));
}

QString relative(const QString& file, const QString& path)
{
    if (path.startsWith('/') || path.startsWith('\\') || (path.size() >= 2 && path.at(1) == ':')) {
        return {};
    }
    return QDir::cleanPath(directory(file) + path);
}

} // namespace treemcp::ModulePaths
