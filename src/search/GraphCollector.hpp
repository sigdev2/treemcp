#ifndef TREEMCP_GRAPHCOLLECTOR_HPP
#define TREEMCP_GRAPHCOLLECTOR_HPP

#include "GraphIndex.hpp"

#include <string_view>

namespace treemcp::Graph {

// Only this pass holds handles into the current tree. Nested functions own their
// own calls, even when a surrounding function also contains a call to that name.
class Collector {
public:
    Collector(Index& data, const QByteArray& bytes) :
            index(data),
            source(bytes),
            file(data.files.last())
    {
    }

    QString run(TSNode root);

private:
    struct Definition {
        qsizetype id;
        TSNode body;
        TSNode parameters;
    };

    struct WalkContext {
        qsizetype owner;
        qsizetype scope;
        int depth;
        bool exported = false;
        qsizetype declarationScope = -1;
        bool conditional = false;
        TSNode pattern {};
        bool classMember = false;

        qsizetype bindingScope() const
        {
            return declarationScope < 0 ? scope : declarationScope;
        }
    };

    Index& index;
    const QByteArray& source;
    File& file;
    QHash<const void*, Definition> definitions;
    QString walkIssue;
    qsizetype visited = 0;

    void walk(TSNode node, WalkContext context);
    void walkFunction(TSNode node, const WalkContext& context);
    void walkClass(TSNode node, const WalkContext& context);
    void walkNamespace(TSNode node, const WalkContext& context);
    bool opensBlock(std::string_view type, qsizetype owner) const;
    void walkChildren(TSNode node, WalkContext context, bool firstIterable);
    bool testBody(TSNode node, qsizetype scope, int depth);
    qsizetype childScope(qsizetype parent);
    QString text(TSNode node);
    bool simpleCallee(TSNode node, QString& spelling, int depth);
    QString spellingOf(TSNode node);
    void call(TSNode node, qsizetype owner, qsizetype scope);
    QString callee(TSNode node, int depth = 0);
    void invocation(TSNode node, qsizetype owner, qsizetype scope);
    void inspect(TSNode node, qsizetype owner, qsizetype scope, int depth, bool applied = false);

    void recordBindings(TSNode node, const WalkContext& context);
    void bindPythonFunction(Bindings& outer, const QString& name, bool conditional);
    void bind(Bindings& scope, const QString& name, const Target& target = Target {}, uint32_t start = 0);
    void pythonImport(TSNode node, Bindings& bindings, bool conditional);
    void bindPythonImport(Bindings& bindings, const QString& local, const Target& target, const QString& module);
    void scriptExports(TSNode node);
    void scriptImport(TSNode node, Bindings& bindings);
    qsizetype varScope(qsizetype scope, qsizetype owner) const;
    void pythonPattern(TSNode node, Bindings& bindings, int depth = 0);
    uint32_t visibleAfterInitializer(TSNode declaration, qsizetype scope) const;
    void names(TSNode node, Bindings& bindings, uint32_t visibleFrom = 0, int depth = 0);
    void importBinding(TSNode node, Bindings& bindings);
    void phpImports(TSNode node, qsizetype scope);
    void namesInPattern(TSNode node, qsizetype scope, int depth);
};

} // namespace treemcp::Graph
#endif // TREEMCP_GRAPHCOLLECTOR_HPP
