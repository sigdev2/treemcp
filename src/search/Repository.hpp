#ifndef TREEMCP_REPOSITORY_HPP
#define TREEMCP_REPOSITORY_HPP

#include "ModuleImports.hpp"

#include <QJsonArray>
#include <QJsonObject>
#include <QStringList>

namespace treemcp {
class ScanMetadata;
struct LanguageDefinition;

const LanguageDefinition* moduleGrammar(const QString& path, const LanguageDefinition* restriction = nullptr);

class Repository {
public:
    Repository(const QJsonObject& options, const SearchStop& observer);
    QString collect(TSNode root, const QByteArray& source, const QString& path);
    bool finished() const
    {
        return index.full;
    }
    QJsonObject finish(ScanMetadata& metadata);

private:
    const QJsonObject plan;
    ModuleImports::Index index;
    const bool mapping;
    const int maxEntries;
    qsizetype remaining = 160 * 1024;
    QStringList limits;
    QJsonArray entries;
    int entryCount = 0;

    void limit(const QString& key);
    bool append(QJsonArray& list, const QJsonObject& item, int maximum, const QString& key);
    QJsonObject inventory();
    QJsonObject dependencies(ScanMetadata& metadata, bool& empty);
};

} // namespace treemcp
#endif // TREEMCP_REPOSITORY_HPP
