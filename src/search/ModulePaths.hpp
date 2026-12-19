#ifndef TREEMCP_MODULEPATHS_HPP
#define TREEMCP_MODULEPATHS_HPP

#include <QString>

namespace treemcp::ModulePaths {
bool scriptLanguage(const QString& language);
bool explicitScriptExtension(const QString& path);
QString directory(const QString& path);
QString stem(QString path);
QString module(const QString& file);
QString pythonModule(const QString& file, QString path);
QString relative(const QString& file, const QString& path);
} // namespace treemcp::ModulePaths
#endif // TREEMCP_MODULEPATHS_HPP
