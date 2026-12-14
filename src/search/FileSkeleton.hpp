#ifndef TREEMCP_FILESKELETON_HPP
#define TREEMCP_FILESKELETON_HPP

#include <QByteArrayView>
#include <QJsonObject>
#include <tree_sitter/api.h>

namespace treemcp {
struct SearchStop;

QJsonObject fileSkeleton(TSNode root, QByteArrayView source, const QJsonObject& arguments, const SearchStop& stop);
} // namespace treemcp

#endif // TREEMCP_FILESKELETON_HPP
