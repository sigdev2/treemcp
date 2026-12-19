#include "DeclarationSource.hpp"

#include "DeclarationSelector.hpp"
#include "Definitions.hpp"
#include "FileSkeleton.hpp"
#include "LanguageRegistry.hpp"
#include "Matches.hpp"
#include "SearchResult.hpp"
#include "Syntax.hpp"

#include <QJsonArray>
#include <QMap>
#include <QStringDecoder>

#include <algorithm>
#include <utility>
#include <vector>

namespace treemcp {
namespace {
using namespace Syntax;

// Some grammars put the declaration prefix on a parent or a preceding sibling.
// Keep the original range as a valid selector for coordinates from outline.
TSRange extent(TSNode node, TSRange range, const QString& language, const SearchStop& stop)
{
    while (!stop.requested()) {
        const auto parent = ts_node_parent(node);
        const auto type = typeOf(parent);
        if (type != "export_statement" && type != "lexical_declaration" && type != "variable_declaration" &&
            type != "field_declaration" && type != "local_variable_declaration" &&
            type != "local_declaration_statement" && type != "property_declaration" && type != "namespace_use_group" &&
            type != "namespace_use_declaration" && type != "init_declarator" && type != "declaration" &&
            type != "type_definition" && type != "template_declaration" && type != "const_declaration" &&
            type != "var_declaration" && type != "type_declaration" && type != "import_declaration" &&
            type != "linkage_specification" && !(language == "python" && type == "assignment"))
        {
            break;
        }
        node = parent;
        range = sourceRange(node);
    }
    if (language == "cpp" || language == "c") {
        const auto type = typeOf(node);
        if (type == "class_specifier" || type == "struct_specifier" || type == "union_specifier" ||
            type == "enum_specifier")
        {
            const auto terminator = ts_node_next_sibling(node);
            if (typeOf(terminator) == ";") {
                range.end_byte = ts_node_end_byte(terminator);
                range.end_point = ts_node_end_point(terminator);
            }
        }
    }
    if (language == "rust" || language == "typescript" || language == "tsx" || language == "javascript" ||
        language == "kotlin")
    {
        for (auto previous = ts_node_prev_named_sibling(node); !ts_node_is_null(previous) && !stop.requested();
             previous = ts_node_prev_named_sibling(previous))
        {
            const auto type = typeOf(previous);
            if (isComment(type)) {
                continue;
            }
            if (type != "attribute_item" && type != "decorator" && type != "annotation") {
                break;
            }
            range.start_byte = ts_node_start_byte(previous);
            range.start_point = ts_node_start_point(previous);
        }
    }
    return range;
}

QJsonObject slice(
    const QString& path,
    const QString& qualified,
    const QString& kind,
    const TSRange& range,
    QByteArrayView bytes,
    int limit)
{
    auto returned = range;
    const auto length = range.end_byte - range.start_byte;
    const bool clipped = length > static_cast<uint32_t>(limit);
    if (clipped) {
        returned.end_byte = range.start_byte + static_cast<uint32_t>(limit);
        while (returned.end_byte > range.start_byte &&
               (static_cast<unsigned char>(bytes[returned.end_byte]) & 0xc0U) == 0x80U)
        {
            --returned.end_byte;
        }
        if (returned.end_byte > range.start_byte && bytes[returned.end_byte - 1] == '\r' &&
            bytes[returned.end_byte] == '\n')
        {
            --returned.end_byte;
        }
        auto& point = returned.end_point;
        point = range.start_point;
        for (auto i = range.start_byte; i < returned.end_byte; ++i) {
            if (bytes[i] == '\n') {
                ++point.row;
                point.column = 0;
            } else {
                ++point.column;
            }
        }
    }
    QStringDecoder decoder(QStringDecoder::Utf8, QStringDecoder::Flag::ConvertInitialBom);
    const QString text = decoder.decode(bytes.sliced(range.start_byte, returned.end_byte - range.start_byte));
    return { { "path", path },
             { "qualifiedName", qualified },
             { "kind", kind },
             { "declarationRange", nodeRange(range) },
             { "textRange", nodeRange(returned) },
             { "text", text },
             { "textTruncated", clipped } };
}

// Keep one extent per selector and at most eight displayed headers, even for
// a file with thousands of overloads. Never use a display limit to prove uniqueness.
struct Selection {
    explicit Selection(const QJsonObject& item) :
            target(item.value("target").toString()),
            kind(item.value("kind").toString()),
            signature(item.value("signature").toString()),
            start(item.value("startByte").toInt(-1))
    {
    }

    QString target;
    QString kind;
    QString signature;
    int start;
    QString qualified;
    QString selectedKind;
    TSRange range {};
    QJsonArray candidates;
    int matches = 0;
    bool shortHeader = false;
    bool incomplete = false;

    bool accepts(const QString& name, const QString& full, const QString& category) const
    {
        return (target == name || target == full) &&
            (kind.isEmpty() || kind == category || (kind == "function" && category == "method"));
    }

    void consider(
        const QString& full,
        const QString& category,
        const TSRange& span,
        uint32_t originalStart,
        const QString& header,
        bool shortened)
    {
        if (start >= 0 && static_cast<uint32_t>(start) != originalStart &&
            static_cast<uint32_t>(start) != span.start_byte)
        {
            return;
        }
        shortHeader |= shortened;
        if (!DeclarationSelector::matchesSignature(header, signature)) {
            return;
        }
        if (++matches == 1) {
            qualified = full;
            selectedKind = category;
            range = span;
        }
        if (matches <= 8) {
            candidates.append(DeclarationSelector::candidate(full, header, span));
        }
    }

    QJsonObject result(const QString& path, const QByteArray& bytes, int limit, bool syntax, const QString& issue) const
    {
        const bool unverified = shortHeader && !signature.isEmpty();
        const bool partial = incomplete || syntax || !issue.isEmpty() || unverified;
        const bool ambiguous = matches > 1;
        const bool clipped = matches > 8 || unverified || (ambiguous && shortHeader);
        QJsonArray limits;
        if (incomplete || !issue.isEmpty()) {
            limits.append("analysis");
        }
        if (unverified || (ambiguous && shortHeader)) {
            limits.append("maxSignatureBytes");
        }
        if (matches > 8) {
            limits.append("candidates");
        }
        QJsonObject row { { "hasSyntaxErrors", syntax }, { "absenceSupported", false }, { "clipped", clipped } };
        if (partial || matches != 1) {
            row.insert("status", partial ? "partial" : ambiguous ? "ambiguous" : "stale");
            row.insert("next", partial ? "reportPartial" : ambiguous ? "chooseTarget" : "refreshTarget");
            row.insert(
                "message",
                !issue.isEmpty() ? issue
                    : partial    ? QStringLiteral("Cannot verify the selection in an incomplete analysis")
                    : ambiguous  ? QStringLiteral("Multiple matching declarations")
                                 : QStringLiteral("Missing declaration or stale selector"));
            row.insert("candidates", candidates);
        } else {
            const auto value = slice(path, qualified, selectedKind, range, bytes, limit);
            const bool truncated = value.value("textTruncated").toBool();
            if (truncated) {
                limits.append("maxTextBytes");
            }
            row.insert("status", SearchResult::statusFor(false, truncated, false));
            row.insert("clipped", truncated);
            row.insert("source", value);
        }
        row.insert("limitsReached", limits);
        return row;
    }
};

QString categoryOf(const Declaration& decl)
{
    if (Definitions::accepts("method", decl)) {
        return "method";
    }
    for (const auto* kind : { "function", "class", "type", "variable", "import" }) {
        if (Definitions::accepts(kind, decl)) {
            return kind;
        }
    }
    return {};
}

// Definitions uses spelling queries for some bindings. Keep only requested
// spellings until the declaration walk has supplied their lexical owners.
struct Binding {
    TSNode node;
    QString name;
    QString kind;
    QString owner;
    bool callable = false;
};

using Bindings = QMap<uint32_t, Binding>;

TSNode bindingNode(TSNode name)
{
    auto node = ts_node_parent(name);
    const auto type = typeOf(node);
    if (type == "type" || type == "aliased_import" || type == "expression_list") {
        node = ts_node_parent(node);
    }
    return node;
}

void collectBindings(
    TSNode root,
    const QByteArray& bytes,
    const LanguageDefinition& language,
    std::vector<Selection>& selections,
    Bindings& bindings,
    const SearchStop& stop)
{
    for (const auto& kind : language.definitionKinds) {
        const auto pattern = Definitions::pattern(language.id, kind, true);
        if (pattern.isEmpty() || stop.requested()) {
            continue;
        }
        QList<Selection*> interested;
        for (auto& selection : selections) {
            if (selection.kind.isEmpty() || selection.kind == kind) {
                interested.append(&selection);
            }
        }
        if (interested.isEmpty()) {
            continue;
        }
        CompiledQuery query;
        const auto status = query.compile(language.language, pattern, stop);
        bool incomplete = std::holds_alternative<QueryDiagnostic>(status) || !query.query;
        if (!incomplete) {
            const auto error = visitMatches(
                root,
                bytes,
                query,
                [&](const TSQueryMatch& match, bool) {
                    const auto node = match.captures[0].node;
                    const auto offset = ts_node_start_byte(node);
                    const auto length = ts_node_end_byte(node) - offset;
                    if (length > 1024) {
                        return true;
                    }
                    const auto name = QString::fromUtf8(bytes.constData() + offset, length);
                    for (auto* selection : std::as_const(interested)) {
                        const auto& target = selection->target;
                        if (target != name &&
                            (!target.endsWith(name) || (!target.endsWith("." + name) && !target.endsWith("::" + name))))
                        {
                            continue;
                        }
                        // Continue checking other spellings. Only selectors that
                        // could match an omitted binding lose their uniqueness proof.
                        if (bindings.size() >= 4096) {
                            selection->incomplete = true;
                            continue;
                        }
                        bindings.insert(offset, { bindingNode(node), name, kind, {} });
                        break;
                    }
                    return true;
                },
                incomplete,
                stop);
            incomplete |= !error.isEmpty();
        }
        if (incomplete) {
            for (auto* selection : std::as_const(interested)) {
                selection->incomplete = true;
            }
        }
    }
}

} // namespace

QList<QJsonObject> declarationSources(
    TSNode root,
    const QByteArray& bytes,
    const QList<QJsonObject>& selectors,
    int maxTextBytes,
    const SearchStop& stop)
{
    const auto file = selectors.first().value("file").toString();
    const auto language = selectors.first().value("language").toString();
    const auto separator = language == "rust" || language == "cpp" || language == "c" ? "::" : ".";
    std::vector<Selection> selections;
    for (const auto& item : selectors) {
        selections.emplace_back(item);
    }
    Bindings bindings;
    const bool syntax = ts_node_has_error(root);
    QString issue;
    if (!syntax) {
        collectBindings(root, bytes, *LanguageRegistry::getLanguage(language), selections, bindings, stop);
        const auto wanted = [&](const Declaration& decl) {
            for (auto it = bindings.lowerBound(decl.range.start_byte);
                 it != bindings.end() && it.key() < decl.range.end_byte && !stop.requested();
                 ++it)
            {
                if (decl.identifier.start_byte == it.key()) {
                    // A script arrow is both a function and a variable declaration.
                    it->callable = decl.kind == "function";
                } else {
                    it->owner = decl.qualified;
                }
            }
            const auto category = categoryOf(decl);
            return !category.isEmpty() &&
                std::any_of(selections.begin(), selections.end(), [&](const Selection& selection) {
                    return selection.accepts(decl.name, decl.qualified, category);
                });
        };
        const QJsonObject options { { "operation", "source" },
                                    { "language", language },
                                    { "maxSignatureBytes", 2048 } };
        issue = visitDeclarations(
            root,
            bytes,
            options,
            stop,
            [&](const Declaration& decl) {
                const auto category = categoryOf(decl);
                const auto range = extent(decl.node, decl.range, language, stop);
                const auto header = QString::fromUtf8(decl.signature);
                for (auto& selection : selections) {
                    if (selection.accepts(decl.name, decl.qualified, category)) {
                        selection
                            .consider(decl.qualified, category, range, decl.range.start_byte, header, decl.clipped);
                    }
                }
                return !stop.requested();
            },
            wanted);
        for (const auto& binding : std::as_const(bindings)) {
            if (stop.requested()) {
                break;
            }
            const auto qualified = binding.owner.isEmpty() ? binding.name : binding.owner + separator + binding.name;
            const auto original = sourceRange(binding.node);
            const auto range = extent(binding.node, original, language, stop);
            for (auto& selection : selections) {
                if ((!binding.callable || !selection.kind.isEmpty()) &&
                    selection.accepts(binding.name, qualified, binding.kind))
                {
                    if (qualified.toUtf8().size() > 1024) {
                        selection.incomplete = true;
                        continue;
                    }
                    selection.consider(qualified, binding.kind, range, original.start_byte, binding.name, false);
                }
            }
        }
    }
    QList<QJsonObject> rows;
    for (const auto& selection : selections) {
        rows.append(selection.result(file, bytes, maxTextBytes, syntax, issue));
    }
    return rows;
}

} // namespace treemcp
