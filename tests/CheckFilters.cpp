#include "WorkspaceFilter.hpp"

#include <QElapsedTimer>

#include <algorithm>
#include <array>
#include <cstdio>
#include <utility>

int main()
{
    if (!qputenv("QT_ENABLE_REGEXP_JIT", QByteArrayLiteral("0"))) {
        return 1;
    }
    const std::array<char, 1> buffer { '/' };
    const QByteArrayView empty(buffer.data() + buffer.size(), 0);
    if (!treemcp::pathBasename({}).isEmpty() || !treemcp::pathBasename(empty).isEmpty() ||
        !treemcp::pathBasename("dir/").isEmpty() || treemcp::pathBasename("file") != "file" ||
        treemcp::pathBasename("src/sub/file") != "file")
    {
        return 1;
    }
    QList<QStringList> names;
    for (int i = 0; i < 1024; ++i) {
        const auto suffix = i % 2 ? ".py" : ".txt";
        names.append(QStringList { "src", "modules", QString(102, 'a') + "b" + QString::number(1000 + i) + suffix });
    }
    for (const auto* pattern : { "*.py", "src/**/[a-c]*b????.py", "*a*a*a*a*a*b????.py", "*a*a*a*a*ab?.py" }) {
        const auto glob = treemcp::WorkspaceGlob::compile(QString::fromLatin1(pattern));
        if (!glob) {
            return 1;
        }
        std::array<qint64, 11> samples {};
        for (auto& elapsed : samples) {
            int matches = 0;
            QElapsedTimer clock;
            clock.start();
            for (const auto& path : std::as_const(names)) {
                const auto match = glob->matches(path, false);
                if (!match) {
                    return 1;
                }
                matches += int(*match);
            }
            elapsed = clock.nsecsElapsed();
            if (matches != (QByteArrayView(pattern).endsWith("ab?.py") ? 0 : 512)) {
                return 1;
            }
        }
        std::sort(samples.begin(), samples.end());
        std::printf("%s: median %lld ns/name\n", pattern, samples[5] / names.size());
    }
}
