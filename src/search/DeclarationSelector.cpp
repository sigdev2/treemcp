#include "DeclarationSelector.hpp"

#include "FileSkeleton.hpp"

#include <QJsonArray>

namespace treemcp {

QString DeclarationSelector::normalize(QJsonObject& args)
{
    for (const auto* key : { "target", "signature" }) {
        if (args.contains(key)) {
            const auto text = args.value(key).toString().trimmed();
            if (text.isEmpty()) {
                return "Expected nonblank target and signature";
            }
            args.insert(key, text);
        }
    }
    if (args.contains("signature") && args.contains("startByte")) {
        return "Select by signature or startByte, not both";
    }
    return {};
}

bool DeclarationSelector::matchesSignature(const QString& text, const QString& signature)
{
    return signature.isEmpty() || text == signature || text.endsWith(" " + signature);
}

QJsonObject DeclarationSelector::candidate(const QString& qualified, const QString& signature, const TSRange& range)
{
    return { { "qualifiedName", qualified },
             { "signature", signature },
             { "startRow", qint64 { range.start_point.row } },
             { "startByte", qint64 { range.start_byte } } };
}

DeclarationSelector::DeclarationSelector(const QJsonObject& options, const QString& delimiter) :
        args(options),
        separator(delimiter),
        target(options.value("target").toString()),
        start(options.value("startByte").toInt(-1))
{
}

void DeclarationSelector::consider(qsizetype id, const QString& qualified, const TSRange& declaration)
{
    if ((start < 0 || declaration.start_byte == static_cast<uint32_t>(start)) &&
        (target == qualified || target == qualified.section(separator, -1)))
    {
        collision |= offsets.contains(declaration.start_byte);
        offsets.insert(declaration.start_byte, { id, qualified });
    }
}

QJsonObject DeclarationSelector::finish(
    TSNode root,
    const QByteArray& source,
    const SearchStop& stop,
    bool full,
    bool incomplete,
    qsizetype& rootId)
{
    QJsonArray candidates;
    bool clipped = false;
    const auto problem = [&](const QString& status, const QString& message) {
        return QJsonObject {
            { "status", status },          { "message", message },
            { "absenceSupported", false }, { "next", status == "ambiguous" ? "chooseTarget" : "refreshTarget" },
            { "candidates", candidates },  { "clipped", clipped }
        };
    };
    if (full || incomplete || collision || ts_node_has_error(root)) {
        auto reply = problem("partial", "Cannot establish a unique definition in an incomplete root index");
        if (full) {
            reply.insert("limitsReached", QJsonArray { "index" });
            reply.insert("clipped", true);
        }
        return reply;
    }
    if (offsets.isEmpty()) {
        return problem("stale", "Missing definition or stale location");
    }
    const auto signature = args.value("signature").toString();
    if (offsets.size() == 1 && signature.isEmpty()) {
        rootId = offsets.cbegin().value().id;
        return {};
    }
    int selected = 0;
    bool signatureClipped = false;
    auto options = args;
    options.insert("maxSignatureBytes", 2048);
    const auto candidate = [&](const Declaration& decl) {
        const auto it = offsets.constFind(decl.range.start_byte);
        return it != offsets.cend() && it->qualified == decl.qualified;
    };
    const auto issue = visitDeclarations(
        root,
        source,
        options,
        stop,
        [&](const Declaration& decl) {
            const auto offset = decl.range.start_byte;
            const auto id = offsets.value(offset).id;
            if (decl.clipped) {
                signatureClipped = decl.clipped;
                clipped |= signatureClipped;
                return false;
            }
            offsets.remove(offset);
            const auto text = QString::fromUtf8(decl.signature);
            if (!matchesSignature(text, signature)) {
                return !offsets.isEmpty();
            }
            ++selected;
            rootId = id;
            if (candidates.size() < 8) {
                candidates.append(DeclarationSelector::candidate(decl.qualified, text, decl.range));
            } else {
                clipped = true;
            }
            return !offsets.isEmpty();
        },
        candidate);
    if (!offsets.isEmpty() || !issue.isEmpty()) {
        auto reply = problem("partial", "Cannot verify all candidate signatures");
        reply.insert("limitsReached", QJsonArray { signatureClipped ? "maxSignatureBytes" : "analysis" });
        return reply;
    }
    if (selected == 0) {
        return problem("stale", "No matching signature");
    }
    if (selected > 1) {
        return problem("ambiguous", "Multiple matching definitions");
    }
    return {};
}

} // namespace treemcp
