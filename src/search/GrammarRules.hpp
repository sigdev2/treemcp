#ifndef TREEMCP_GRAMMARRULES_HPP
#define TREEMCP_GRAMMARRULES_HPP

#include <QByteArrayView>
#include <QString>
#include <tree_sitter/api.h>

#include <string_view>

namespace treemcp {
struct SearchStop;
}

namespace treemcp::GrammarRules {

// A missing kind means a transparent wrapper. A missing body on a
// prototype still permits a signature, but never a call graph root.
struct Header {
    QString kind;
    TSNode name {};
    TSNode body {};
    TSNode stopBefore {};
    TSNode receiver {};
};

struct JavaName {
    TSNode node {};
    QString key;
};

bool handles(const QString& language);
bool closure(std::string_view type);
inline bool zigContainer(std::string_view type)
{
    return type == "struct_declaration" || type == "enum_declaration" || type == "union_declaration" ||
        type == "opaque_declaration";
}
QString qualifiedName(TSNode name, QByteArrayView source, qsizetype limit, const SearchStop& stop);
JavaName javaName(TSNode declaration, QByteArrayView source, qsizetype limit, const SearchStop& stop);
TSNode equationName(TSNode node);
TSNode importName(const QString& language, TSNode node, QByteArrayView source);
Header header(const QString& language, TSNode node, QByteArrayView source);

} // namespace treemcp::GrammarRules
#endif // TREEMCP_GRAMMARRULES_HPP
