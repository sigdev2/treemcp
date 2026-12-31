#include "DeclarationSelector.hpp"

#include "FileSkeleton.hpp"

#include <algorithm>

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

DeclarationSelector::DeclarationSelector(const QJsonObject& options) :
        target(options.value("target").toString()),
        signature(options.value("signature").toString()),
        start(options.value("startByte").toInt(-1))
{
}

void DeclarationSelector::consider(
    qsizetype id,
    const QString& qualified,
    QStringView local,
    const TSRange& declaration)
{
    if ((start < 0 || declaration.start_byte == static_cast<uint32_t>(start)) &&
        (target == qualified || target == local))
    {
        selected = id; // Fast path when there is exactly one candidate and no signature filter.
        collision |= offsets.contains(declaration.start_byte);
        offsets.insert(declaration.start_byte, { id, qualified });
    }
}

void DeclarationSelector::resolve(
    std::span<DeclarationSelector> selections,
    TSNode root,
    const QByteArray& source,
    QJsonObject options,
    const SearchStop& stop)
{
    // Only overloads and explicit signatures need a second pass. Share it
    // across all selectors, keeping just the bounded candidate previews.
    qsizetype pending = 0;
    for (auto& item : selections) {
        if (item.collision) {
            item.offsets.clear();
        } else if (item.offsets.size() == 1 && item.signature.isEmpty()) {
            item.matches = 1;
            item.offsets.clear();
        } else {
            item.needsHeaders = !item.offsets.isEmpty();
            pending += item.offsets.size();
        }
    }
    if (!pending) {
        return;
    }
    options.insert("maxSignatureBytes", 2048);
    const auto wanted = [&](const Declaration& decl) {
        return std::any_of(selections.begin(), selections.end(), [&](const auto& item) {
            const auto it = item.offsets.constFind(decl.range.start_byte);
            return it != item.offsets.cend() && it->qualified == decl.qualified;
        });
    };
    const auto issue = visitDeclarations(
        root,
        source,
        options,
        stop,
        [&](const Declaration& decl) {
            const auto text = QString::fromUtf8(decl.signature);
            for (auto& item : selections) {
                const auto it = item.offsets.constFind(decl.range.start_byte);
                if (it == item.offsets.cend() || it->qualified != decl.qualified) {
                    continue;
                }
                if (decl.clipped) {
                    item.signatureClipped = item.clipped = true;
                    pending -= item.offsets.size();
                    item.offsets.clear();
                    continue;
                }
                if (matchesSignature(text, item.signature)) {
                    ++item.matches;
                    item.selected = it->id;
                    if (item.candidates.size() < 8) {
                        item.candidates.append(candidate(decl.qualified, text, decl.range));
                    } else {
                        item.clipped = true;
                    }
                }
                item.offsets.erase(it);
                --pending;
            }
            return pending != 0;
        },
        wanted);
    for (auto& item : selections) {
        item.failed = !item.offsets.isEmpty() || (!issue.isEmpty() && item.needsHeaders);
    }
}

QJsonObject DeclarationSelector::result(bool full, bool incomplete, qsizetype& rootId) const
{
    const auto problem = [&](const QString& status, const QString& message, QJsonArray limits = {}) {
        const auto next = status == "partial" ? "reportPartial"
            : status == "ambiguous"           ? "chooseTarget"
                                              : "refreshTarget";
        QJsonObject reply { { "status", status }, { "message", message },       { "absenceSupported", false },
                            { "next", next },     { "candidates", candidates }, { "clipped", clipped || full } };
        if (matches > 8) {
            limits.append("candidates");
        }
        if (!limits.isEmpty()) {
            reply.insert("limitsReached", limits);
        }
        return reply;
    };
    if (full || incomplete || collision) {
        return problem(
            "partial",
            "Cannot establish a unique definition in an incomplete root index",
            full ? QJsonArray { "index" } : QJsonArray {});
    }
    if (failed || signatureClipped) {
        return problem(
            "partial",
            "Cannot verify all candidate signatures",
            { signatureClipped ? "maxSignatureBytes" : "analysis" });
    }
    if (matches == 0) {
        return problem("stale", needsHeaders ? "No matching signature" : "Missing definition or stale location");
    }
    if (matches > 1) {
        return problem("ambiguous", "Multiple matching definitions");
    }
    rootId = selected;
    return {};
}

} // namespace treemcp
