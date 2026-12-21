#include "SearchCatalog.hpp"

#include <QJsonArray>
#include <QJsonObject>

#include <iterator>

namespace treemcp::SearchCatalog {
namespace {
using Op = Operation;
constexpr Operations GRAPH { Op::Callers, Op::Callees, Op::Tests };
constexpr Operations REPOSITORY { Op::RepositoryMap, Op::Dependencies };
constexpr auto SCOPED = REPOSITORY | GRAPH | Op::Definitions | Op::References | Op::Metrics;
constexpr auto ALL = SCOPED | Op::Outline | Op::NodeAt | Op::Source;
constexpr Spec SPECS[] = { { Op::Outline, "outline", Input::FileOrItems, "file_skeleton", "signatures" },
                           { Op::Source, "source", Input::FileOrItems, "declaration_source", "source" },
                           { Op::Callers, "callers", Input::CallRoot, "call_graph", "calls" },
                           { Op::Callees, "callees", Input::CallRoot, "call_graph", "calls" },
                           { Op::Tests, "tests", Input::CallRoot, "call_graph", "tests" },
                           { Op::Definitions, "definitions", Input::FileOrScope, "structural_search", "names" },
                           { Op::References, "references", Input::FileOrScope, "identifier_search", "references" },
                           { Op::NodeAt, "node_at", Input::File, "node_at", "syntax" },
                           { Op::Metrics, "metrics", Input::FileOrScope, "file_metrics", "summary" },
                           { Op::RepositoryMap, "repository_map", Input::Repository, "module_graph", "inventory" },
                           { Op::Dependencies, "dependencies", Input::Repository, "module_graph", "imports" } };
} // namespace

const Spec* find(const QString& name)
{
    for (const auto& spec : SPECS) {
        if (name == spec.name) {
            return &spec;
        }
    }
    return nullptr;
}

QStringList names(Operations supported)
{
    QStringList result;
    for (const auto& spec : SPECS) {
        if (supported.testFlag(spec.operation)) {
            result.append(QString::fromLatin1(spec.name));
        }
    }
    return result;
}

QStringList names()
{
    return names(ALL);
}

const QList<SearchOption>& options()
{
    static const QList<SearchOption> fields {
        { "file",
          "file",
          "One project-relative file. Definition or starting module for graphs.",
          ALL & ~Operations(Op::RepositoryMap) },
        { "item",
          "items",
          "Repeat for independent files. Outline takes a path. Source takes a JSON object with id, file and target.",
          { Op::Outline, Op::Source },
          Value::Item },
        { "scope", "scope", "File or directory to search. Repeat to combine scopes.", SCOPED, Value::List },
        { "language",
          "language",
          "Grammar ID (see call languages). Optional for repository_map and dependencies. Otherwise required for scope alone and ambiguous files.",
          ALL },
        { "kind",
          "kinds",
          "One source kind or repeat for definitions. Functions include methods.",
          Op::Definitions,
          Value::List },
        { "kind", "kind", "One declaration kind for source.", Op::Source },
        { "name", "name", "Exact local definition or identifier spelling.", { Op::Definitions, Op::References } },
        { "prefix", "prefix", "Literal local name prefix instead of --name.", Op::Definitions },
        { "owner", "owner", "Exact qualified owner, optionally with --name or --prefix.", Op::Definitions },
        { "qualified-name",
          "qualifiedName",
          "Exact full name instead of --owner, --name or --prefix.",
          Op::Definitions },
        { "documentation",
          "documentation",
          "Include documentation status and summary.",
          { Op::Outline, Op::Definitions },
          Value::Flag },
        { "missing-docs",
          "missingDocs",
          "Only declarations missing documentation.",
          { Op::Outline, Op::Definitions },
          Value::Flag },
        { "max-doc-bytes",
          "maxDocBytes",
          "Documentation bytes per summary (1-2048, default 256).",
          { Op::Outline, Op::Definitions },
          Value::Number,
          256,
          Requirement::DocSummary },
        { "breakdown", "breakdown", "Explain function complexity by decision kind.", Op::Metrics, Value::Flag },
        { "min-complexity", "minComplexity", "Minimum function complexity (inclusive).", Op::Metrics, Value::Number },
        { "min-lines", "minLines", "Minimum physical function lines (inclusive).", Op::Metrics, Value::Number },
        { "min-nesting", "minNesting", "Minimum control nesting (inclusive).", Op::Metrics, Value::Number },
        { "details",
          "details",
          "Include definition signatures or per-function metrics.",
          { Op::Definitions, Op::Metrics },
          Value::Flag },
        { "totals-only",
          "totalsOnly",
          "Scoped metrics without individual file or function counts.",
          Op::Metrics,
          Value::Flag,
          QJsonValue::Undefined,
          Requirement::Scope },
        { "explicit-ranges",
          "explicitRanges",
          "Use nameRange and declarationRange in definitions or outlines.",
          { Op::Definitions, Op::Outline },
          Value::Flag },
        { "row", "row", "Zero-based source row for node_at.", Op::NodeAt, Value::Number },
        { "column", "column", "Zero-based UTF-8 byte column for node_at.", Op::NodeAt, Value::Number },
        { "max-ancestors", "maxAncestors", "Named parents for node_at.", Op::NodeAt, Value::Number, 8 },
        { "max-children", "maxChildren", "Named children for node_at.", Op::NodeAt, Value::Number, 0 },
        { "max-text-bytes",
          "maxTextBytes",
          "UTF-8 bytes per source (1-32768, default 4096) or node (0-4096, default 0).",
          { Op::NodeAt, Op::Source },
          Value::Number,
          0,
          Requirement::None,
          { { Op::Source, 4096 } } },
        { "target", "target", "Local or qualified declaration name for source or calls.", GRAPH | Op::Source },
        { "impact", "impact", "Show shortest paths and affected files for callers.", Op::Callers, Value::Flag },
        { "change",
          "changes",
          "Changed declaration or range as a JSON object. Repeat for callers --impact instead of --file and --target.",
          Op::Callers,
          Value::Change },
        { "signature", "signature", "Select an overload by signature.", GRAPH | Op::Source },
        { "start-byte",
          "startByte",
          "UTF-8 byte offset for node_at or declaration start for source or calls.",
          GRAPH | Op::NodeAt | Op::Source,
          Value::Number },
        { "direction",
          "direction",
          "Module traversal from --file, forward (default) or reverse.",
          Op::Dependencies,
          Value::Text,
          QStringLiteral("forward") },
        { "destination", "destination", "Project-relative end file for a shortest import path.", Op::Dependencies },
        { "depth",
          "depth",
          "Graph depth (tests default to 3, others to 1).",
          GRAPH | Op::Dependencies,
          Value::Number,
          1,
          Requirement::None,
          { { Op::Tests, 3 } } },
        { "include",
          "include",
          "Include matching files. Repeat for more patterns.",
          SCOPED,
          Value::List,
          QJsonValue::Undefined,
          Requirement::Scope },
        { "exclude",
          "exclude",
          "Exclude matching paths. Repeat for more patterns.",
          SCOPED,
          Value::List,
          QJsonValue::Undefined,
          Requirement::Scope },
        { "max-files",
          "maxFiles",
          "File budget including the definition file.",
          SCOPED,
          Value::Number,
          256,
          Requirement::Scope },
        { "max-matches",
          "maxMatches",
          "Limit per definition kind or per reference search.",
          { Op::Definitions, Op::References },
          Value::Number,
          100 },
        { "max-entries",
          "maxEntries",
          "Limit per ranked map list (default 10), outline or detailed functions.",
          { Op::Outline, Op::Metrics, Op::RepositoryMap },
          Value::Number,
          256,
          Requirement::Details,
          { { Op::RepositoryMap, 10 } } },
        { "max-signature-bytes",
          "maxSignatureBytes",
          "UTF-8 byte limit per signature.",
          { Op::Outline, Op::Definitions },
          Value::Number,
          512,
          Requirement::Details },
        { "max-nodes", "maxNodes", "Maximum graph nodes.", GRAPH | Op::Dependencies, Value::Number, 128 },
        { "max-edges",
          "maxEdges",
          "Maximum graph edges and unresolved sites.",
          GRAPH | Op::Dependencies,
          Value::Number,
          256 },
        { "deadline-ms", "deadlineMs", "Search deadline in milliseconds.", ALL, Value::Number },
        { "dry-run", "dryRun", "Show the normalized plan without reading source files.", ALL, Value::Flag }
    };
    return fields;
}

bool SearchOption::applies(Operation operation, const QJsonObject& args) const
{
    if (!operations.testFlag(operation)) {
        return false;
    }
    switch (requirement) {
    case Requirement::Scope:
        return args.contains("scope");
    case Requirement::Details:
        return operation == Op::Outline || operation == Op::RepositoryMap || args.value("details").toBool();
    case Requirement::DocSummary:
        return args.value("documentation").toBool() && !args.value("missingDocs").toBool();
    case Requirement::None:
        return true;
    }
    return false;
}

QJsonValue SearchOption::defaultFor(Operation operation) const
{
    return overrides.value(operation, defaultValue);
}

static bool validDefault(const QJsonValue& value, const QJsonObject& field)
{
    if (value.isUndefined()) {
        return true;
    }
    if (value.isString()) {
        return field.value("type") == "string" && field.value("enum").toArray().contains(value);
    }
    const auto number = value.toInt();
    return field.value("type") == "integer" && value.isDouble() && value.toDouble() == number &&
        number >= field.value("minimum").toInt() && number <= field.value("maximum").toInt();
}

bool matchesSchema(const QJsonObject& properties)
{
    const auto choices = properties.value("operation").toObject().value("enum").toArray();
    if (choices.size() != std::ssize(SPECS) || !properties.contains("projectRoot") ||
        properties.size() != options().size() + 2)
    {
        return false;
    }
    for (const auto& spec : SPECS) {
        if (!choices.contains(QString::fromLatin1(spec.name))) {
            return false;
        }
    }
    for (const auto& option : options()) {
        const auto field = properties.value(QString::fromLatin1(option.field)).toObject();
        const auto type = field.value("type").toString();
        if (!validDefault(option.defaultValue, field)) {
            return false;
        }
        for (auto it = option.overrides.cbegin(); it != option.overrides.cend(); ++it) {
            if (!option.operations.testFlag(it.key()) || !validDefault(it.value(), field)) {
                return false;
            }
        }
        switch (option.value) {
        case Value::Text:
            if (type != "string") {
                return false;
            }
            break;
        case Value::Number:
            if (type != "integer") {
                return false;
            }
            break;
        case Value::Flag:
            if (type != "boolean") {
                return false;
            }
            break;
        case Value::List:
            if (type != "array" && !field.contains("anyOf")) {
                return false;
            }
            break;
        case Value::Change:
        case Value::Item:
            if (type != "array" || field.value("items").toObject().value("type") != "object") {
                return false;
            }
            break;
        }
    }
    return true;
}

Work work(const QJsonObject& plan)
{
    const auto* spec = find(plan.value("operation").toString());
    const bool preview = plan.value("dryRun").toBool();
    const bool graph = !preview && spec && (spec->input == Input::CallRoot || spec->input == Input::Repository);
    const auto items = plan.value("items").toArray().size();
    const auto kinds = plan.value("kinds").toArray().size();
    const int weight = preview ? 1 : graph ? 12 : (items || plan.contains("scope")) ? 4 : 2;
    return { graph, !preview, weight + static_cast<int>(items + kinds) };
}

} // namespace treemcp::SearchCatalog
