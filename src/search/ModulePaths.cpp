#include "ModulePaths.hpp"

#include "LanguageRegistry.hpp"

#include <QDir>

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

QString stem(QString path)
{
    if (path.lastIndexOf('.') > path.lastIndexOf('/')) {
        path.truncate(path.lastIndexOf('.'));
    }
    return path;
}

QString module(const QString& file)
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

std::optional<QString> pythonModule(const QString& file, QString path)
{
    if (path.startsWith('.')) {
        auto base = directory(file);
        path.remove(0, 1);
        while (path.startsWith('.')) {
            if (base.isEmpty()) {
                return std::nullopt;
            }
            base.chop(1);
            base = directory(base);
            path.remove(0, 1);
        }
        path = base + path.replace('.', '/');
        if (path.endsWith('/')) {
            path.chop(1);
        }
    } else {
        path.replace('.', '/');
    }
    return path;
}

QString relative(const QString& file, const QString& path)
{
    return QDir::cleanPath(directory(file) + path);
}

} // namespace treemcp::ModulePaths
