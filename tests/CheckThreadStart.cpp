#include <QCoreApplication>
#include <QFile>
#include <QJsonDocument>
#include <QJsonObject>
#include <QProcess>
#include <QTemporaryDir>
#include <cstdio>

namespace {

bool run(const QString& driver, const QStringList& arguments, int failAt, int expected, const QByteArray& input = {})
{
    QProcess process;
    auto env = QProcessEnvironment::systemEnvironment();
    env.insert("TREEMCP_TEST_THREAD_FAILURE", QString::number(failAt));
    process.setProcessEnvironment(env);
    process.start(driver, arguments);
    if (!process.waitForStarted(5000) || process.write(input) != input.size()) {
        return false;
    }
    process.closeWriteChannel();
    if (!process.waitForFinished(5000) || process.exitStatus() != QProcess::NormalExit) {
        return false;
    }
    const auto diagnostics = process.readAllStandardError().replace("\r\n", "\n");
    const auto output = process.readAllStandardOutput();
    const auto count = QByteArray::number(expected);
    if (!diagnostics.contains("Test threads " + count + '/' + count + '\n')) {
        std::fprintf(stderr, "Expected %d started and joined threads, stderr: %s\n", expected, diagnostics.constData());
        return false;
    }
    if (failAt) {
        return process.exitCode() == 1 && output.isEmpty() && diagnostics.contains("Cannot start MCP stdio:") &&
            diagnostics.contains("test thread start");
    }
    const auto data = QJsonDocument::fromJson(output).object();
    return process.exitCode() == 0 && output.count('\n') == 1 && !data.isEmpty() &&
        (input.isEmpty() || (data.value("id") == 42 && data.value("result").isObject()));
}

} // namespace

int main(int argc, char** argv)
{
    QCoreApplication app(argc, argv);
    const auto driver = app.arguments().value(1);
    QTemporaryDir workspace;
    QFile file(workspace.filePath("one.py"));
    if (!file.open(QIODevice::WriteOnly) || file.write("item\n") != 5) {
        return 1;
    }
    file.close();
    for (int workers : { 1, 4 }) {
        const QStringList args { "--workspace-root", workspace.path(), "--workers", QString::number(workers) };
        for (int failAt = 1; failAt <= workers + 2; ++failAt) {
            if (!run(driver, args, failAt, failAt - 1)) {
                return 1;
            }
        }
        if (!run(driver, args, 0, workers + 2, "{\"jsonrpc\":\"2.0\",\"id\":42,\"method\":\"ping\"}\n")) {
            return 1;
        }
    }
    const QString scope = R"({"language":"python","query":"(identifier) @n","paths":["one.py"]})";
    const QString batch = R"({"paths":["one.py"],"queries":[{"id":"q","language":"python","query":"(identifier) @n"}]})";
    const QString validation = R"json({"language":"python","query":"(identifier)"})json";
    const QString tree = R"({"language":"python","path":"one.py"})";
    const QString source = R"({"language":"python","query":"(identifier) @n","source":"item"})";
    const QString path = R"({"language":"python","query":"(identifier) @n","path":"one.py"})";
    for (int workers : { 1, 8 }) {
        const QStringList args { "--workspace-root", workspace.path(), "--workers", QString::number(workers), "call" };
        const std::pair<QStringList, int> cases[] {
            { { "languages" }, 0 },
            { { "query_validate", "--args", validation }, 0 },
            { { "syntax_tree", "--args", tree }, 0 },
            { { "structural_search", "--args", source }, 0 },
            { { "structural_search", "--args", path }, 0 },
            { { "structural_search", "--args", scope }, workers == 1 ? 0 : workers },
            { { "batch_search", "--args", batch }, workers },
        };
        for (const auto& [command, count] : cases) {
            if (!run(driver, args + command, 0, count)) {
                return 1;
            }
        }
    }
    return 0;
}
