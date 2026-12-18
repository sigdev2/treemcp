#ifndef TREEMCP_NODEAT_HPP
#define TREEMCP_NODEAT_HPP

#include <QByteArray>
#include <QJsonObject>

struct TSLanguage;

namespace treemcp {
struct SearchStop;

QJsonObject
    nodeAt(const QByteArray& source, const TSLanguage* language, const QJsonObject& plan, const SearchStop& stop);
} // namespace treemcp

#endif // TREEMCP_NODEAT_HPP
