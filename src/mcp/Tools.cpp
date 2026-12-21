#include "Tools.hpp"
#include "SearchProfile.hpp"
#include "Workspace.hpp"

#include "BatchSearch.hpp"
#include "Definitions.hpp"
#include "JsonRpc.hpp"
#include "LanguageRegistry.hpp"
#include "SearchCatalog.hpp"
#include "SearchPlan.hpp"
#include "SingleFile.hpp"

#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>

#include <algorithm>

namespace treemcp::Tools {
namespace {

void setItemLimit(QJsonObject& descriptor, const QString& schemaName, const QString& field, int limit)
{
    auto schema = descriptor.value(schemaName).toObject();
    auto properties = schema.value("properties").toObject();
    auto array = properties.value(field).toObject();
    array.insert("maxItems", limit);
    properties.insert(field, array);
    schema.insert("properties", properties);
    descriptor.insert(schemaName, schema);
}

QJsonArray textContent(const QString& text)
{
    return { QJsonObject { { "type", "text" }, { "text", text } } };
}

QString validateShape(const QJsonObject& schema, const QJsonObject& properties, const QJsonObject& arguments)
{
    for (auto it = arguments.begin(); it != arguments.end(); ++it) {
        if (!properties.contains(it.key())) {
            QString key = it.key().left(80);
            if (!key.isEmpty() && key.back().isHighSurrogate()) {
                key.chop(1);
            }
            return QStringLiteral("Unknown argument: %1").arg(key);
        }
    }
    const QJsonObject dependencies = schema.value("dependentRequired").toObject();
    const auto hasRequired = [&](const QJsonArray& keys) {
        return std::all_of(keys.begin(), keys.end(), [&](const QJsonValue& key) {
            return arguments.contains(key.toString());
        });
    };
    for (auto it = dependencies.begin(); it != dependencies.end(); ++it) {
        if (arguments.contains(it.key()) && !hasRequired(it.value().toArray())) {
            return QStringLiteral("Workspace filters require paths");
        }
    }
    const QJsonArray alternatives = schema.value("oneOf").toArray();
    if (!alternatives.isEmpty()) {
        int selected = 0;
        for (const auto option : alternatives) {
            selected += hasRequired(option.toObject().value("required").toArray()) ? 1 : 0;
        }
        if (selected != 1) {
            return QStringLiteral("Select exactly one source input");
        }
    }
    return {};
}

bool withinTextLimit(const QJsonObject& spec, const QJsonValue& value)
{
    if (!spec.contains("x-maxUtf8Bytes")) {
        return true;
    }
    const auto bytes = value.toString().toUtf8().size();
    return bytes >= spec.value("minLength").toInt() && bytes <= spec.value("x-maxUtf8Bytes").toInt();
}

QString validateString(const QString& key, const QJsonObject& spec, const QJsonValue& value)
{
    if (!value.isString()) {
        return QStringLiteral("Invalid value for %1").arg(key);
    }
    const auto allowed = spec.value("enum").toArray();
    if (!allowed.isEmpty() && !allowed.contains(value)) {
        QStringList choices;
        for (const auto choice : allowed) {
            choices.append(choice.toString());
        }
        return QStringLiteral("Invalid value for %1. Expected one of %2").arg(key, choices.join(", "));
    }
    if (!withinTextLimit(spec, value)) {
        return QStringLiteral("%1 is outside its UTF-8 byte limit").arg(key);
    }
    return {};
}

QString validateArguments(const QJsonObject& schema, QJsonObject& arguments);

QString validateList(const QString& key, const QJsonObject& spec, const QJsonValue& value, QJsonObject& arguments)
{
    const auto entries = value.toArray();
    if (!value.isArray() || entries.size() < spec.value("minItems").toInt() ||
        entries.size() > spec.value("maxItems").toInt())
    {
        return QStringLiteral("Invalid list for %1").arg(key);
    }
    QJsonArray validated;
    const auto item = spec.value("items").toObject();
    const bool objects = item.value("type") == "object";
    const auto allowed = item.value("enum").toArray();
    for (const auto entry : entries) {
        if (objects) {
            if (!entry.isObject()) {
                return QStringLiteral("Expected an object in %1").arg(key);
            }
            auto object = entry.toObject();
            const QString error = validateArguments(item, object);
            if (!error.isEmpty()) {
                return error;
            }
            validated.append(object);
        } else if (
            !entry.isString() || (!allowed.isEmpty() && !allowed.contains(entry)) || !withinTextLimit(item, entry))
        {
            return QStringLiteral("Invalid entry for %1").arg(key);
        }
    }
    if (objects) {
        arguments.insert(key, validated);
    }
    return {};
}

QString validateArguments(const QJsonObject& schema, QJsonObject& arguments)
{
    const QJsonObject properties = schema.value("properties").toObject();
    if (const auto error = validateShape(schema, properties, arguments); !error.isEmpty()) {
        return error;
    }
    const QJsonArray required = schema.value("required").toArray();
    for (auto it = properties.begin(); it != properties.end(); ++it) {
        const QString key = it.key();
        auto spec = it.value().toObject();
        auto value = arguments.value(key);
        // A scalar and a list of the same strings share validation and one plan.
        if (spec.contains("anyOf")) {
            spec = spec.value("anyOf").toArray().last().toObject();
            if (value.isString()) {
                value = QJsonArray { value };
                arguments.insert(key, value);
            }
        }
        if (value.isUndefined()) {
            if (required.contains(key)) {
                return QStringLiteral("Missing argument: %1").arg(key);
            }
            if (spec.contains("default")) {
                arguments.insert(key, spec.value("default"));
            }
        } else if (spec.value("type") == "boolean") {
            if (!value.isBool()) {
                return QStringLiteral("Expected boolean for %1").arg(key);
            }
        } else if (spec.value("type") == "array") {
            if (const auto error = validateList(key, spec, value, arguments); !error.isEmpty()) {
                return error;
            }
        } else if (spec.value("type") == "string") {
            if (const auto error = validateString(key, spec, value); !error.isEmpty()) {
                return error;
            }
        } else {
            const int integer = value.toInt(-1);
            if (integer < spec.value("minimum").toInt() || integer > spec.value("maximum").toInt()) {
                return QStringLiteral("Invalid integer for %1").arg(key);
            }
        }
    }
    return {};
}

QJsonObject languageList()
{
    QJsonArray languages;
    for (const LanguageDefinition& language : LanguageRegistry::getLanguages()) {
        languages.append(
            QJsonObject { { "id", language.id },
                          { "extensions", QJsonArray::fromStringList(language.extensions) },
                          { "definitionKinds", QJsonArray::fromStringList(language.definitionKinds) },
                          { "templateVersion", Definitions::VERSION },
                          { "operations", QJsonArray::fromStringList(SearchCatalog::names(language.operations)) } });
    }
    return { { "languages", languages } };
}

} // namespace

QJsonObject toolError(const QJsonValue& id, const QString& message, const QString& code)
{
    QJsonObject result { { "isError", true }, { "content", textContent(message) } };
    if (!code.isEmpty()) {
        result.insert("_meta", QJsonObject { { "treemcp/errorCode", code } });
    }
    return JsonRpc::success(id, result);
}

QJsonObject dataReply(const QJsonValue& id, const QJsonObject& data)
{
    return JsonRpc::success(
        id,
        { { "structuredContent", data },
          { "content", textContent(QString::fromUtf8(SearchProfile::compactJson(QJsonDocument(data)))) } });
}

Catalog::Catalog() :
        Catalog(DEFAULT_BATCH_QUERIES, WorkspaceMode::Project, MAX_FILE_BYTES)
{
}

Catalog::Catalog(int maxBatchQueries, std::optional<WorkspaceMode> mode, qsizetype maxFileBytes) :
        workspaceMode(mode),
        batchLimit(maxBatchQueries)
{
    for (const QString& name : { QStringLiteral("languages"),
                                 QStringLiteral("query_validate"),
                                 QStringLiteral("syntax_tree"),
                                 QStringLiteral("symbol_search"),
                                 QStringLiteral("structural_search"),
                                 QStringLiteral("batch_search"),
                                 QStringLiteral("check_workspace"),
                                 QStringLiteral("release_workspace") })
    {
        if (!mode && (name == "check_workspace" || name == "release_workspace")) {
            continue;
        }
        QFile file(QStringLiteral(":/schemas/%1.json").arg(name));
        if (!file.open(QIODevice::ReadOnly)) {
            tools = {};
            return;
        }
        auto descriptor = QJsonDocument::fromJson(file.readAll()).object();
        if (descriptor.value("name") != name) {
            tools = {};
            return;
        }
#ifdef TREEMCP_SEARCH_PROFILE
        // The test profiler writes events even for discovery and validation.
        if (SearchProfile::enabled()) {
            descriptor.remove("annotations");
        }
#endif
        if (name == "batch_search") {
            setItemLimit(descriptor, "inputSchema", "queries", maxBatchQueries);
            setItemLimit(descriptor, "outputSchema", "items", maxBatchQueries);
        }
        auto schema = descriptor.value("inputSchema").toObject();
        auto properties = schema.value("properties").toObject();
        if (name == "symbol_search") {
            if (!SearchCatalog::matchesSchema(properties)) {
                tools = {};
                return;
            }
            // A location from an outline must be usable in both the request and the returned plan.
            const auto setOffsetLimit = [maxFileBytes](QJsonObject& fields) {
                for (const auto* key : { "startByte", "row", "column" }) {
                    auto offset = fields.value(key).toObject();
                    offset.insert("maximum", maxFileBytes);
                    fields.insert(key, offset);
                }
                for (const auto* list : { "changes", "items" }) {
                    auto group = fields.value(list).toObject();
                    auto item = group.value("items").toObject();
                    auto selectors = item.value("properties").toObject();
                    for (const auto* key : { "startByte", "endByte" }) {
                        if (selectors.contains(key)) {
                            auto offset = selectors.value(key).toObject();
                            offset.insert("maximum", maxFileBytes);
                            selectors.insert(key, offset);
                        }
                    }
                    item.insert("properties", selectors);
                    group.insert("items", item);
                    fields.insert(list, group);
                }
            };
            setOffsetLimit(properties);
            auto kinds = properties.value("kinds").toObject();
            auto alternatives = kinds.value("anyOf").toArray();
            auto list = alternatives.at(1).toObject();
            const auto kindLimit = std::min(maxBatchQueries, list.value("maxItems").toInt());
            list.insert("maxItems", kindLimit);
            alternatives[1] = list;
            kinds.insert("anyOf", alternatives);
            if (kindLimit == 1) {
                // Clients can present the tool description without nested array constraints.
                descriptor.insert(
                    "description",
                    QStringLiteral("Server limit --max-batch-queries 1. For definitions specify one kind per call. "
                                   "For classes and functions request kinds=\"class\" first, then kinds=\"function\" "
                                   "after success. ") +
                        descriptor.value("description").toString());
                kinds.insert(
                    "description",
                    "Definitions only. Specify one kind explicitly when the language defaults to both class and function.");
            }
            properties.insert("kinds", kinds);
            if (!mode) {
                properties.remove("projectRoot");
                schema.insert("required", QJsonArray { "operation" });
            }
            schema.insert("properties", properties);
            descriptor.insert("inputSchema", schema);
            auto output = descriptor.value("outputSchema").toObject();
            auto fields = output.value("properties").toObject();
            auto plan = fields.value("plan").toObject();
            auto planFields = plan.value("properties").toObject();
            setOffsetLimit(planFields);
            plan.insert("properties", planFields);
            fields.insert("plan", plan);
            setItemLimit(fields, "plan", "kinds", kindLimit);
            setItemLimit(fields, "evidence", "items", kindLimit);
            output.insert("properties", fields);
            descriptor.insert("outputSchema", output);
        }
        if (properties.contains("workspaceId") && name != "release_workspace") {
            if (!mode) {
                properties.remove("workspaceId");
                schema.insert("properties", properties);
                schema.remove("not");
            } else if (*mode == WorkspaceMode::MultiProject) {
                const QJsonArray workspaceId { "workspaceId" };
                if (properties.contains("source")) {
                    schema.insert(
                        "if",
                        QJsonObject { { "not", QJsonObject { { "required", QJsonArray { "source" } } } } });
                    schema.insert("then", QJsonObject { { "required", workspaceId } });
                } else {
                    auto required = schema.value("required").toArray();
                    required.append("workspaceId");
                    schema.insert("required", required);
                }
            }
            descriptor.insert("inputSchema", schema);
        }
        tools.append(descriptor);
    }
}

QJsonObject Catalog::list(const QJsonValue& id, const QJsonObject& params) const
{
    if (params.contains("cursor")) {
        return JsonRpc::error(id, -32602, QStringLiteral("Invalid tool list cursor"));
    }
    if (tools.isEmpty()) {
        return JsonRpc::error(id, -32603, QStringLiteral("Cannot read the embedded tool catalog"));
    }
    return JsonRpc::success(id, { { "tools", tools } });
}

QJsonObject planDeadline(const QJsonValue& id)
{
    auto data = SearchPlan::failure("failed", "Request deadline exceeded");
    data.insert("limitsReached", QJsonArray { "deadlineMs" });
    return dataReply(id, data);
}

QJsonObject deadlineReply(const QJsonValue& id, const QJsonObject& reply)
{
    auto data = reply.value("result").toObject().value("structuredContent").toObject();
    if (data.value("deadlineExceeded").toBool()) {
        return reply;
    }
    return batchDeadlineReply(id, std::move(data));
}

QJsonObject batchDeadlineReply(const QJsonValue& id, QJsonObject data)
{
    if (!data.contains("items")) {
        return toolError(id, QStringLiteral("Request deadline exceeded"));
    }
    auto items = data.value("items").toArray();
    for (qsizetype i = 0; i < items.size(); ++i) {
        auto item = items.at(i).toObject();
        item.insert("incomplete", true);
        items[i] = item;
    }
    data.insert("items", items);
    data.insert("deadlineExceeded", true);
    data.insert("incomplete", true);
    return dataReply(id, data);
}

QByteArray wireLine(const QJsonObject& reply, [[maybe_unused]] bool preparedInWorker)
{
#ifdef TREEMCP_SEARCH_PROFILE
    const auto started = SearchProfile::Clock::now();
#endif
    auto line = QJsonDocument(reply).toJson(QJsonDocument::Compact);
    line.append('\n');
#ifdef TREEMCP_SEARCH_PROFILE
    SearchProfile::wireSerialized(
        reply.value("id"),
        SearchProfile::Clock::now() - started,
        line.size(),
        preparedInWorker);
#endif
    return line;
}

QJsonObject execute(
    const QJsonValue& id,
    const QString& name,
    const QJsonObject& arguments,
    const Workspace& workspace,
    const SearchStop& stop,
    Scheduler& scheduler,
    FileJobs* files,
    QByteArray* prepared)
{
    const SearchProfile::Request profile(id, name);
    const bool batch = name == "batch_search";
    const auto respond = [&](QJsonObject reply) {
        if (prepared) {
            *prepared = wireLine(reply, true);
        }
        return reply;
    };
    if (!batch && stop.requested()) {
        return respond(name == "symbol_search" ? planDeadline(id) : deadlineReply(id));
    }
    const auto result = name == "symbol_search" ? SingleFile::Result(SearchPlan::execute(arguments, &workspace, stop))
        : batch                                 ? batchSearch(id, arguments, workspace, stop, scheduler, *files)
                                                : SingleFile::run(name, arguments, workspace, stop, scheduler, files);
    if (stop.cancelled.load()) {
        return {};
    }
    if (!batch && stop.requested()) {
        return respond(name == "symbol_search" ? planDeadline(id) : deadlineReply(id));
    }
    if (const auto* failure = std::get_if<QString>(&result)) {
        return respond(toolError(id, *failure));
    }
    const auto reply = dataReply(id, std::get<QJsonObject>(result));
    if (prepared) {
        *prepared = wireLine(reply, true);
        const auto limit = batch ? arguments.value("maxResponseBytes").toInt() : MAX_RESPONSE_BYTES;
        if (prepared->size() > limit) {
            return respond(toolError(
                id,
                batch ? QStringLiteral("Response exceeds maxResponseBytes")
                      : QStringLiteral("Response exceeds byte limit")));
        }
    } else if (!batch && SearchProfile::compactJson(QJsonDocument(reply)).size() + 1 > MAX_RESPONSE_BYTES) {
        return toolError(id, QStringLiteral("Response exceeds byte limit"));
    }
    return reply;
}

std::optional<QJsonObject> Catalog::call(const QJsonValue& id, const QJsonObject& params, const Runner& run) const
{
    if (tools.isEmpty()) {
        return JsonRpc::error(id, -32603, QStringLiteral("Cannot read the embedded tool catalog"));
    }
    const QJsonValue name = params.value("name");
    const QJsonValue arguments = params.value("arguments");
    if (!name.isString() || (!arguments.isUndefined() && !arguments.isObject()) || params.contains("task")) {
        return JsonRpc::error(
            id,
            -32602,
            QStringLiteral("Expected a tool name and optional arguments object for a synchronous call"));
    }
    if (!workspaceMode) {
        if (name == "check_workspace" || name == "release_workspace") {
            return JsonRpc::error(id, -32602, QStringLiteral("%1 is only available over MCP").arg(name.toString()));
        }
        if (arguments.toObject().contains("workspaceId")) {
            return toolError(
                id,
                QStringLiteral("workspaceId is only available over MCP. Use --workspace-root for call."));
        }
    }
    for (const auto tool : tools) {
        const QJsonObject descriptor = tool.toObject();
        if (name != descriptor.value("name")) {
            continue;
        }
        QJsonObject args = arguments.toObject();
        const auto schema = descriptor.value("inputSchema").toObject();
        const QString error = validateArguments(schema, args);
        if (name == "symbol_search") {
            if (!error.isEmpty()) {
                for (const auto* field : { "operation", "language" }) {
                    const auto choices =
                        schema.value("properties").toObject().value(field).toObject().value("enum").toArray();
                    if (args.value(field).isString() && !choices.contains(args.value(field))) {
                        return dataReply(id, SearchPlan::failure("unsupported", error));
                    }
                }
                return dataReply(id, SearchPlan::failure("invalid", error));
            }
            const auto response = SearchPlan::prepare(args, batchLimit);
            if (!response.isEmpty()) {
                return dataReply(id, response);
            }
        }
        if (!error.isEmpty()) {
            return toolError(id, error);
        }
        if (schema.value("properties").toObject().contains("workspaceId")) {
            if (args.contains("source") && args.contains("workspaceId")) {
                return toolError(id, QStringLiteral("workspaceId is only valid with path or paths"));
            }
            if (workspaceMode == WorkspaceMode::MultiProject && !args.contains("source") &&
                !args.contains("workspaceId"))
            {
                return toolError(id, QStringLiteral("Missing argument: workspaceId"));
            }
        }
        if (name == "batch_search") {
            const QString problem = validateBatch(args);
            if (!problem.isEmpty()) {
                return toolError(id, problem);
            }
        }
        if (name == "languages") {
            return dataReply(id, languageList());
        }
        return run(name.toString(), args);
    }
    return JsonRpc::error(id, -32602, QStringLiteral("Unknown tool"));
}

} // namespace treemcp::Tools
