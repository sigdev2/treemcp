#include "TestDiscovery.hpp"

#include "FileSkeleton.hpp"
#include "GrammarRules.hpp"
#include "SearchStop.hpp"
#include "Syntax.hpp"

namespace treemcp::TestDiscovery {
namespace {
using namespace Syntax;

QString text(TSNode node, QByteArrayView source)
{
    if (ts_node_is_null(node)) {
        return {};
    }
    const auto length = ts_node_end_byte(node) - ts_node_start_byte(node);
    return length > 1024 ? QString() : QString::fromUtf8(source.sliced(ts_node_start_byte(node), length));
}

// Inspect only attribute names in the declaration header. Never search bodies,
// comments or annotation arguments for marker strings.
bool marked(TSNode node, const QString& language, QByteArrayView source, const SearchStop& stop, int depth)
{
    const auto type = typeOf(node);
    if (type == "attribute" || type == "annotation" || type == "marker_annotation") {
        auto name = field(node, "name");
        if (ts_node_is_null(name)) {
            name = firstNamed(node);
            if (typeOf(name) == "constructor_invocation") {
                name = firstNamed(name);
            }
        }
        const auto key = GrammarRules::qualifiedName(name, source, 1024, stop);
        auto marker = (key.isEmpty() ? text(name, source) : key).section('.', -1).section('\\', -1);
        if (language == "rust") {
            return marker.section("::", -1) == "test";
        }
        if (language == "csharp") {
            if (marker.endsWith("Attribute")) {
                marker.chop(9);
            }
            return marker == "Test" || marker == "TestCase" || marker == "TestMethod" || marker == "Fact" ||
                marker == "Theory";
        }
        return marker == "Test" ||
            ((language == "java" || language == "kotlin") &&
             (marker == "ParameterizedTest" || marker == "RepeatedTest"));
    }
    bool found = false;
    children(node, [&](TSNode child, std::string_view key) {
        const auto kind = typeOf(child);
        if (depth < 4 &&
            (kind == "modifiers" || kind == "attribute_list" || kind == "attribute_group" ||
             kind == "marker_annotation" || kind == "annotation" || kind == "attribute"))
        {
            found = marked(child, language, source, stop, depth + 1);
        }
        return !found && key != "body" && key != "name" && !stop.requested();
    });
    return found;
}
} // namespace

QString classify(
    const Declaration& declaration,
    const QString& language,
    const QString& path,
    QByteArrayView source,
    const SearchStop& stop)
{
    const auto& name = declaration.name;
    const auto node = declaration.function;
    if (language == "rust") {
        for (auto attr = ts_node_prev_named_sibling(node); !ts_node_is_null(attr) && !stop.requested();
             attr = ts_node_prev_named_sibling(attr))
        {
            if (isComment(typeOf(attr))) {
                continue;
            }
            if (typeOf(attr) != "attribute_item") {
                break;
            }
            if (marked(attr, language, source, stop, 0)) {
                return "attribute";
            }
        }
    } else if (
        language == "java" || language == "kotlin" || language == "swift" || language == "php" || language == "csharp")
    {
        if (marked(node, language, source, stop, 0)) {
            return language == "java" || language == "kotlin" ? "annotation" : "attribute";
        }
    }
    if ((language == "cpp" || language == "c") && (name == "TEST" || name == "TEST_F" || name == "TEST_P")) {
        return "macro";
    }
    if (((language == "python" || language == "ruby" || language == "c" || language == "cpp" ||
          language == "haskell") &&
         name.startsWith("test_")) ||
        (language == "haskell" && name.startsWith("prop_")) ||
        ((language == "swift" || language == "php") && declaration.member && name.startsWith("test")) ||
        (language == "go" && !declaration.member && path.endsWith("_test.go") && name.startsWith("Test") &&
         (name.size() == 4 || !name.at(4).isLower())))
    {
        return "name";
    }
    return {};
}

Callback callback(TSNode call, bool script, QByteArrayView source)
{
    const auto method = field(call, script ? "function" : "method");
    if (typeOf(method) != "identifier" || !ts_node_is_null(field(call, "receiver"))) {
        return {};
    }
    const auto name = text(method, source);
    const bool suite = name == "describe" || name == "suite" || (!script && name == "context");
    if (!suite && name != "it" && name != "test" && (script || name != "specify")) {
        return {};
    }
    const auto label = firstNamed(field(call, "arguments"));
    if (typeOf(label) != "string") {
        return {};
    }
    const auto fn = script ? scriptValue(namedChild(field(call, "arguments"), 1)) : field(call, "block");
    if (script && !scriptFunctionValue(typeOf(fn))) {
        return {};
    }
    const auto body = field(fn, "body");
    const auto parameters = field(fn, "parameters");
    const auto title = text(label, source);
    if (title.isEmpty() || (!script && !ts_node_is_null(parameters)) ||
        !ts_node_is_null(firstNamed(label, "interpolation")))
    {
        return {};
    }
    return { body, ts_node_is_null(parameters) ? field(fn, "parameter") : parameters, name + " " + title, suite };
}

} // namespace treemcp::TestDiscovery
