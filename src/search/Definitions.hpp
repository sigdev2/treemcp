#ifndef TREEMCP_DEFINITIONS_HPP
#define TREEMCP_DEFINITIONS_HPP

#include "Documentation.hpp"
#include "Query.hpp"

#include <QJsonArray>
#include <QJsonObject>
#include <QStringList>

#include <vector>

namespace treemcp {
class ScanMetadata;
struct Declaration;
struct LanguageDefinition;
namespace Definitions {

inline constexpr int VERSION = 1;

bool accepts(const QString& kind, const Declaration& decl);

struct Item {
    QString kind;
    const CompiledQuery* query = nullptr;
    QJsonArray names;
    QString error;
    bool partial = false;
    bool clipped = false;
    bool full = false;
};

class Search {
public:
    Search(const QJsonObject& plan, const LanguageDefinition& grammar, const SearchStop& stop);
    bool finished() const;
    QString collect(TSNode root, const QByteArray& source, const QString& path);
    const std::vector<Item>& results() const
    {
        return items;
    }
    QJsonObject finish(ScanMetadata& metadata) const;

private:
    const QJsonObject options;
    const SearchStop& stop;
    const QString filter;
    const QString ownerPrefix;
    const QString qualified;
    const QString prefix;
    const QByteArray literal;
    const QByteArray beginning;
    Cursor cursor { nullptr, ts_query_cursor_delete };
    const Documentation documentation;
    const bool details;
    const bool explicitRanges;
    const int maxMatches;
    std::vector<Item> items;
    QStringList reached;
    qsizetype remaining = 160 * 1024;

    void limit(Item& item, const QString& key, bool full = true);
    void add(Item& item, const QString& path, const TSRange& range, const QString& name, QJsonObject extra = {});
};

} // namespace Definitions
} // namespace treemcp
#endif // TREEMCP_DEFINITIONS_HPP
