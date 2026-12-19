#include "SearchResult.hpp"

#include <QJsonArray>

namespace treemcp::SearchResult {

QJsonObject result(const QString& status, const QString& next)
{
    return { { "status", status }, { "next", next }, { "absenceSupported", status == "empty" } };
}

QString statusFor(bool partial, bool clipped, bool empty)
{
    if (partial) {
        return "partial";
    }
    if (clipped) {
        return "clipped";
    }
    return empty ? "empty" : "complete";
}

QJsonObject finish(const QJsonObject& plan, QJsonObject data, SearchCatalog::Operation operation)
{
    using Op = SearchCatalog::Operation;
    const auto singleFile = [&] {
        return QJsonObject { { "files", QJsonArray { plan.value("file") } },
                             { "filesRead", 1 },
                             { "treeBuilds", 1 },
                             { "filesTruncated", false } };
    };
    if (operation == Op::Source && !plan.contains("items") && data.contains("hasSyntaxErrors")) {
        data.insert("scanned", singleFile());
        if (data.contains("source")) {
            const auto selected = data.take("source");
            data.insert("evidence", QJsonObject { { "source", selected } });
            data.insert("next", data.value("clipped").toBool() ? "reportClipping" : "cite");
            data.insert("unresolvedDispatch", false);
        }
    }
    if (data.contains("status")) {
        data.insert("plan", plan);
        return data;
    }
    QJsonObject evidence;
    const auto limits = data.value("limitsReached").toArray();
    bool empty = data.value("empty").toBool();
    bool unresolved = false;
    if (plan.contains("items") || operation == Op::Metrics || operation == Op::References ||
        operation == Op::Dependencies || operation == Op::RepositoryMap)
    {
        evidence = data.value("evidence").toObject();
    } else if (operation == Op::Callers || operation == Op::Callees || operation == Op::Tests) {
        for (const auto* key :
             { "nodes", "edges", "ambiguous", "unresolved", "impact", "affectedFiles", "tests", "hints", "changes" })
        {
            evidence.insert(key, data.value(key));
        }
        unresolved = !data.value("unresolved").toArray().isEmpty() || !data.value("ambiguous").toArray().isEmpty();
        empty = !unresolved &&
            (operation == Op::Tests ? data.value("tests").toArray().isEmpty() && data.value("hints").toArray().isEmpty()
                                    : data.value("edges").toArray().isEmpty());
    } else if (operation == Op::Outline || operation == Op::NodeAt) {
        data.insert("scope", singleFile());
        if (operation == Op::NodeAt) {
            evidence = data.value("evidence").toObject();
        } else {
            if (data.contains("issue")) {
                data.insert(
                    "diagnostics",
                    QJsonArray { QJsonObject { { "path", plan.value("file") }, { "message", data.value("issue") } } });
            }
            evidence.insert("entries", data.value("entries"));
            empty = data.value("entries").toArray().isEmpty();
        }
    } else {
        evidence.insert("items", data.value("items"));
    }
    const bool partial = data.value("incomplete").toBool() || data.value("hasSyntaxErrors").toBool();
    const bool clipped = data.value("truncated").toBool();
    const auto status = statusFor(partial, clipped, empty);
    QString next = "cite";
    if (partial) {
        next = "reportPartial";
    } else if (clipped) {
        next = "reportClipping";
    } else if (unresolved) {
        next = "separateUnresolved";
    }
    auto reply = result(status, next);
    reply.insert("plan", plan);
    reply.insert("scanned", data.value("scope"));
    reply.insert("evidence", evidence);
    reply.insert("limitsReached", limits);
    reply.insert("unresolvedDispatch", unresolved);
    reply.insert("clipped", clipped);
    reply.insert("hasSyntaxErrors", data.value("hasSyntaxErrors").toBool());
    if (!data.value("diagnostics").toArray().isEmpty()) {
        reply.insert("diagnostics", data.value("diagnostics"));
    }
    return reply;
}

} // namespace treemcp::SearchResult
