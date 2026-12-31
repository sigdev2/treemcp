#include "GraphIndex.hpp"

#include "GrammarRules.hpp"
#include "GraphCollector.hpp"
#include "ModulePaths.hpp"

namespace treemcp::Graph {
using namespace ModulePaths;

QString Site::lookupName(const QString& language) const
{
    const auto name = parentheses ? spelling.sliced(parentheses, spelling.size() - 2 * parentheses) : spelling;
    if (language == "ruby" && name.contains("::")) {
        auto path = name.startsWith("::") ? name.mid(2) : name;
        return path.replace("::", ".");
    }
    return language == "php" ? phpKey(phpName(name).replace("::", ".")) : name;
}

Index::Index(const QJsonObject& options, const SearchStop& observer) :
        arguments(options),
        stop(observer),
        language(options.value("language").toString()),
        native(language == "c" || language == "cpp"),
        script(scriptLanguage(language)),
        useHeaders(GrammarRules::handles(language)),
        includeTests(options.value("operation") == "tests" || options.value("impact").toBool()),
        separator(native || language == "rust" ? "::" : ".")
{
}

bool Index::charge(qsizetype characters)
{
    // Reserve space for each record even for empty or repeated spellings.
    const auto bytes = 192 + characters * 2;
    if (bytes > remaining) {
        full = true;
        return false;
    }
    remaining -= bytes;
    return true;
}

QString Index::collect(const QString& path, const QByteArray& source, TSNode root)
{
    if (!charge(2 * path.size())) {
        return {};
    }
    QString domain;
    if (language == "python") {
        domain = pythonModuleKey(path);
    } else if (script || language == "zig") {
        domain = path;
    } else if (language == "rust" || language == "haskell" || language == "go") {
        domain = stem(path);
    } else if (useHeaders) {
        domain = QStringLiteral(".");
    }
    files.append({ path, domain, script ? stem(path) : QString(), scopes.size() });
    scopes.emplaceBack();
    return Collector(*this, source).run(root);
}

} // namespace treemcp::Graph
