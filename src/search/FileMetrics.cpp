#include "FileMetrics.hpp"

#include "FileSkeleton.hpp"
#include "Matches.hpp"
#include "SingleFile.hpp"
#include "Syntax.hpp"

#include <algorithm>

namespace treemcp {
namespace {

using namespace Syntax;

// Preorder with a bounded cursor stack, including anonymous missing tokens.
// The visitor can prune a subtree (comments or a nested callable).
template<class Visitor>
bool walk(TSNode root, const SearchStop& stop, const Visitor& visit)
{
    constexpr int MAX_DEPTH = 256;
    auto cursor = ts_tree_cursor_new(root);
    const auto guard = qScopeGuard([&cursor] { ts_tree_cursor_delete(&cursor); });
    int depth = 0;
    bool complete = true;
    while (!stop.requested()) {
        const auto node = ts_tree_cursor_current_node(&cursor);
        if (visit(node, depth) && ts_node_child_count(node) > 0) {
            if (depth == MAX_DEPTH) {
                complete = false;
            } else if (ts_tree_cursor_goto_first_child(&cursor)) {
                ++depth;
                continue;
            }
        }
        while (depth && !ts_tree_cursor_goto_next_sibling(&cursor)) {
            ts_tree_cursor_goto_parent(&cursor);
            --depth;
        }
        if (!depth) {
            return complete;
        }
    }
    return false;
}

bool decision(std::string_view type)
{
    return type == "if_statement" || type == "elif_clause" || type == "if_expression" || type == "for_statement" ||
        type == "for_in_statement" || type == "enhanced_for_statement" || type == "for_range_loop" ||
        type == "for_expression" || type == "while_statement" || type == "while_expression" || type == "do_statement" ||
        type == "loop_expression" || type == "conditional_expression" || type == "ternary_expression" ||
        type == "catch_clause" || type == "except_clause" || type == "match_arm" || type == "case_clause" ||
        type == "expression_case" || type == "type_case" || type == "switch_case" || type == "switch_label" ||
        type == "case_statement";
}

bool callable(std::string_view type)
{
    return type == "function_definition" || type == "function_declaration" ||
        type == "generator_function_declaration" || type == "generator_function" || type == "function_item" ||
        type == "method_definition" || type == "method_declaration" || type == "constructor_declaration" ||
        type == "lambda" || type == "lambda_expression" || type == "arrow_function" || type == "function_expression" ||
        type == "func_literal" || type == "closure_expression";
}

} // namespace

FileMetrics::FileMetrics(const QJsonObject& options, const SearchStop& observer) :
        plan(options),
        stop(observer),
        maxEntries(options.value("maxEntries").toInt())
{
}

void FileMetrics::Counts::merge(const Counts& file)
{
    totalLines += file.totalLines;
    codeLines += file.codeLines;
    commentLines += file.commentLines;
    declarations += file.declarations;
    functions += file.functions;
    errorNodes += file.errorNodes;
    missingNodes += file.missingNodes;
    longestFunctionLines = std::max(longestFunctionLines, file.longestFunctionLines);
    maxComplexity = std::max(maxComplexity, file.maxComplexity);
    maxNesting = std::max(maxNesting, file.maxNesting);
}

QJsonObject FileMetrics::Counts::json() const
{
    QJsonObject result { { "totalLines", totalLines },     { "codeLines", codeLines },
                         { "commentLines", commentLines }, { "blankLines", totalLines - codeLines - commentLines },
                         { "declarations", declarations }, { "functions", functions },
                         { "errorNodes", errorNodes },     { "missingNodes", missingNodes } };
    if (functions) {
        result.insert("longestFunctionLines", longestFunctionLines);
        result.insert("maxComplexity", maxComplexity);
        result.insert("maxNesting", maxNesting);
    }
    return result;
}

void FileMetrics::collect(TSNode root, const QByteArray& source, const QString& path)
{
    Counts counts;
    // Stream disjoint comment ranges and the gaps between them. No line bitmap.
    qsizetype offset = 0;
    bool code = false;
    bool comment = false;
    const auto endLine = [&] {
        ++counts.totalLines;
        counts.codeLines += code;
        counts.commentLines += comment && !code;
        code = comment = false;
    };
    const auto consume = [&](qsizetype end, bool inComment) {
        while (offset < end) {
            if ((offset & 4095) == 0 && stop.requested()) {
                return;
            }
            const char c = source.at(offset++);
            comment |= inComment;
            if (c == '\n') {
                endLine();
            } else if (!inComment && c != ' ' && c != '\t' && c != '\r' && c != '\f' && c != '\v') {
                code = true;
            }
        }
    };
    incomplete |= !walk(root, stop, [&](TSNode node, int) {
        counts.errorNodes += ts_node_is_error(node);
        counts.missingNodes += ts_node_is_missing(node);
        const auto type = typeOf(node);
        if (type == "comment" || type == "line_comment" || type == "block_comment" || type == "html_comment") {
            consume(ts_node_start_byte(node), false);
            consume(ts_node_end_byte(node), true);
            return false;
        }
        return true;
    });
    consume(source.size(), false);
    if (!source.isEmpty() && !source.endsWith('\n')) {
        endLine();
    }
    incomplete |= !visitDeclarations(root, source, plan, stop, [&](const Declaration& decl) {
        ++counts.declarations;
        if (decl.kind != "function" || ts_node_is_null(decl.body)) {
            return !stop.requested();
        }
        ++counts.functions;
        const auto end = ts_node_end_point(decl.range);
        const int lines = static_cast<int>(end.row - ts_node_start_point(decl.range).row) + (end.column != 0);
        int complexity = 1;
        int nesting = 0;
        QList<int> levels;
        incomplete |= !walk(decl.body, stop, [&](TSNode node, int depth) {
            // A non-decision sibling also ends the preceding decision's subtree.
            while (!levels.isEmpty() && levels.back() >= depth) {
                levels.removeLast();
            }
            const auto type = typeOf(node);
            if (callable(type)) {
                return false;
            }
            if (decision(type)) {
                levels.append(depth);
                ++complexity;
                nesting = std::max(nesting, static_cast<int>(levels.size()));
            }
            return true;
        });
        counts.longestFunctionLines = std::max(counts.longestFunctionLines, lines);
        counts.maxComplexity = std::max(counts.maxComplexity, complexity);
        counts.maxNesting = std::max(counts.maxNesting, nesting);
        if (maxEntries && !functionsFull) {
            functionsFull = functions.size() == maxEntries ||
                !SingleFile::appendEntry(
                                functions,
                                { { "path", path },
                                  { "qualifiedName", decl.qualified },
                                  { "range", nodeRange(decl.range) },
                                  { "lines", lines },
                                  { "complexity", complexity },
                                  { "maxNesting", nesting } },
                                functionBytes);
        }
        return !stop.requested();
    });
    totals.merge(counts);
    if (!filesFull && plan.contains("scope")) {
        auto file = counts.json();
        file.insert("path", path);
        filesFull = !SingleFile::appendEntry(files, file, fileBytes);
    }
}

void FileMetrics::finish(QJsonObject& data) const
{
    QJsonObject evidence { { "totals", totals.json() } };
    if (plan.contains("scope")) {
        evidence.insert("files", files);
    }
    if (maxEntries) {
        evidence.insert("functions", functions);
    }
    auto limits = data.value("limitsReached").toArray();
    if (filesFull) {
        limits.append("fileBytes");
    }
    if (functionsFull) {
        limits.append(functions.size() == maxEntries ? "maxEntries" : "functionBytes");
    }
    if (incomplete) {
        data.insert("incomplete", true);
        limits.append("analysis");
    }
    data.insert("limitsReached", limits);
    data.insert("truncated", data.value("truncated").toBool() || filesFull || functionsFull);
    data.insert("evidence", evidence);
}

} // namespace treemcp
