#ifndef TREEMCP_MODULEPATHS_HPP
#define TREEMCP_MODULEPATHS_HPP

#include <QString>

#include <optional>

namespace treemcp::ModulePaths {
bool scriptLanguage(const QString& language);
bool explicitScriptExtension(const QString& path);
QString directory(const QString& path);
// A project-relative directory key without a trailing slash. Root files use ".".
QString directoryKey(const QString& path);
QString stem(QString path);
QString pythonModuleKey(const QString& file);
QString phpName(QString path);
QString phpKey(QString name);
QString pythonName(QString spelling);
QString pythonPath(QString dottedName);
// The empty path denotes the project root. nullopt means the origin is above it.
std::optional<QString> pythonModule(const QString& file, QString path);
QString relative(const QString& file, const QString& path);
} // namespace treemcp::ModulePaths
#endif // TREEMCP_MODULEPATHS_HPP
