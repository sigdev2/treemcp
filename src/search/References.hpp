#ifndef TREEMCP_REFERENCES_HPP
#define TREEMCP_REFERENCES_HPP

#include "SearchStop.hpp"

#include <QJsonArray>
#include <QJsonObject>
#include <tree_sitter/api.h>

namespace treemcp {

class References {
public:
    References(const QJsonObject& options, const SearchStop& observer);
    QString collect(TSNode root, const QByteArray& source, const QString& path);
    bool finished() const
    {
        return !limit.isEmpty();
    }
    void finish(QJsonObject& data) const;

private:
    const QJsonObject plan;
    const SearchStop& stop;
    const QByteArray name;
    const int maxMatches;
    QJsonArray matches;
    qsizetype remaining = 160 * 1024;
    QString limit;
};

} // namespace treemcp
#endif // TREEMCP_REFERENCES_HPP
