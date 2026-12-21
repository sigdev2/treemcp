#ifndef TREEMCP_SEARCHCATALOG_HPP
#define TREEMCP_SEARCHCATALOG_HPP

#include <QFlags>
#include <QHash>
#include <QJsonValue>
#include <QStringList>

class QJsonObject;

namespace treemcp::SearchCatalog {

enum class Operation {
    Outline = 1,
    Callers = 2,
    Callees = 4,
    Definitions = 8,
    NodeAt = 16,
    Metrics = 32,
    Tests = 64,
    Source = 128,
    References = 256,
    RepositoryMap = 512,
    Dependencies = 1024
};
using Operations = QFlags<Operation>;

enum class Input {
    File,
    FileOrScope,
    FileOrItems,
    CallRoot,
    Repository
};

struct Spec {
    Operation operation;
    const char* name;
    Input input;
    const char* strategy;
    const char* fields;
};

enum class Value {
    Text,
    List,
    Number,
    Flag,
    Item,
    Change
};
enum class Requirement {
    None,
    Scope,
    Details,
    DocSummary
};

struct SearchOption {
    const char* flag;
    const char* field;
    const char* description;
    Operations operations;
    Value value = Value::Text;
    QJsonValue defaultValue = QJsonValue::Undefined;
    Requirement requirement = Requirement::None;
    QHash<Operation, QJsonValue> overrides {};

    bool applies(Operation operation, const QJsonObject& args) const;
    QJsonValue defaultFor(Operation operation) const;
};

const Spec* find(const QString& name);
QStringList names(Operations supported);
QStringList names();
const QList<SearchOption>& options();
// Cross-check the embedded MCP fields against the native CLI and planner.
bool matchesSchema(const QJsonObject& properties);

// Called only after validation and default expansion.
struct Work {
    bool graph;
    bool files;
    int cost;
};
Work work(const QJsonObject& plan);

} // namespace treemcp::SearchCatalog
#endif // TREEMCP_SEARCHCATALOG_HPP
