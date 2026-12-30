#ifndef TREEMCP_DOCUMENTATION_HPP
#define TREEMCP_DOCUMENTATION_HPP

#include <QJsonObject>
#include <tree_sitter/api.h>

namespace treemcp {
struct SearchStop;

// One instance per syntax tree. Sibling declarators can share a leading comment.
class Documentation {
public:
    explicit Documentation(const QJsonObject& options);
    // Missing-only searches skip every other state, including uncertain attachments.
    bool include(
        QJsonObject& entry,
        TSNode node,
        TSNode body,
        QByteArrayView source,
        const SearchStop& stop,
        bool syntaxErrors,
        bool supported = true);

private:
    const QString language;
    const bool enabled;
    const bool missing;
    const int limit;
    TSNode previousAnchor {};
    TSRange previousRange {};
};
} // namespace treemcp
#endif // TREEMCP_DOCUMENTATION_HPP
