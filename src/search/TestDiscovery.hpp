#ifndef TREEMCP_TESTDISCOVERY_HPP
#define TREEMCP_TESTDISCOVERY_HPP

#include <QByteArrayView>
#include <QString>
#include <tree_sitter/api.h>

namespace treemcp {
struct Declaration;
struct SearchStop;
namespace TestDiscovery {

QString classify(
    const Declaration& declaration,
    const QString& language,
    const QString& path,
    QByteArrayView source,
    const SearchStop& stop);

struct Callback {
    TSNode body {};
    TSNode parameters {};
    QString name;
    bool suite = false;
};

Callback callback(TSNode call, bool script, QByteArrayView source);

} // namespace TestDiscovery
} // namespace treemcp
#endif // TREEMCP_TESTDISCOVERY_HPP
