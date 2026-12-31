#include "QueryExplanation.hpp"

#include "SearchStop.hpp"
#include "SingleFile.hpp"

#include <QJsonArray>

namespace treemcp {
namespace {

QString quantifierName(TSQuantifier value)
{
    switch (value) {
    case TSQuantifierZero:
        return {};
    case TSQuantifierOne:
        return "one";
    case TSQuantifierZeroOrOne:
        return "optional";
    case TSQuantifierZeroOrMore:
        return "zeroOrMore";
    case TSQuantifierOneOrMore:
        return "oneOrMore";
    }
    return {};
}

// Check only the first token after grouping. Ignore quoted strings, names
// beginning with underscores and wildcards inside a more specific root.
bool leadingWildcard(QByteArrayView pattern)
{
    while (!pattern.isEmpty()) {
        const char ch = pattern.front();
        if (ch == ';') {
            const auto end = pattern.indexOf('\n');
            if (end < 0) {
                return false;
            }
            pattern = pattern.sliced(end + 1);
        } else if (ch == '(' || ch == ' ' || (ch >= '\t' && ch <= '\r')) {
            pattern = pattern.sliced(1);
        } else {
            return ch == '_' && (pattern.size() == 1 || QByteArrayView(")([\" \t\r\n\f\v@+*?;").contains(pattern[1]));
        }
    }
    return false;
}

} // namespace

QJsonObject queryExplanation(const TSQuery* query, QByteArrayView source, const SearchStop& stop)
{
    constexpr uint32_t MAX_PATTERNS = 64;
    constexpr qsizetype MAX_ITEMS = 64;
    qsizetype remaining = 64 * 1024;
    const auto patterns = ts_query_pattern_count(query);
    const auto captures = ts_query_capture_count(query);
    QJsonArray entries;
    bool truncated = false;
    for (uint32_t i = 0; i < patterns && i < MAX_PATTERNS && !stop.requested(); ++i) {
        QJsonArray bindings, predicates, warnings;
        const auto start = ts_query_start_byte_for_pattern(query, i);
        const auto end = ts_query_end_byte_for_pattern(query, i);
        if (leadingWildcard(source.sliced(start, end - start))) {
            warnings.append("leadingWildcard");
        }
        if (!ts_query_is_pattern_rooted(query, i)) {
            warnings.append("multipleRoots");
        }
        bool repeated = false;
        for (uint32_t j = 0; j < captures && !stop.requested(); ++j) {
            const auto quantifier = ts_query_capture_quantifier_for_id(query, i, j);
            if (quantifier == TSQuantifierZero) {
                continue;
            }
            repeated |= quantifier == TSQuantifierOneOrMore || quantifier == TSQuantifierZeroOrMore;
            if (bindings.size() == MAX_ITEMS) {
                truncated = true;
                continue;
            }
            uint32_t length = 0;
            const char* name = ts_query_capture_name_for_id(query, j, &length);
            bindings.append(QJsonObject { { "name", QString::fromUtf8(name, length) },
                                          { "quantifier", quantifierName(quantifier) } });
        }
        if (repeated) {
            warnings.append("repeatedCapture");
        }
        uint32_t count = 0;
        const auto* steps = ts_query_predicates_for_pattern(query, i, &count);
        for (uint32_t j = 0; j < count; ++j) {
            if (j != 0 && steps[j - 1].type != TSQueryPredicateStepTypeDone) {
                continue;
            }
            if (predicates.size() == MAX_ITEMS) {
                truncated = true;
                break;
            }
            uint32_t length = 0;
            const char* name = ts_query_string_value_for_id(query, steps[j].value_id, &length);
            predicates.append(QString::fromUtf8(name, length));
        }
        if (!SingleFile::appendEntry(
                entries,
                { { "startByte", qint64 { start } },
                  { "captures", bindings },
                  { "predicates", predicates },
                  { "warnings", warnings } },
                remaining))
        {
            break;
        }
    }
    return { { "patterns", entries },
             { "captureCount", qint64 { captures } },
             { "supportedPredicates", QJsonArray { "eq?", "not-eq?", "any-of?" } },
             { "truncated", truncated || entries.size() < patterns } };
}

} // namespace treemcp
