#include "Framer.hpp"
#include "JsonRpc.hpp"
#include "Tools.hpp"

#include <QDebug>
#include <QJsonDocument>

namespace {

bool checkFrames()
{
    treemcp::Framer framer;
    QList<QByteArray> records;
    const auto collect = [&records](QByteArrayView bytes) {
        records.append(bytes.toByteArray());
        return true;
    };
    const QByteArray limit(treemcp::Framer::MAX_FRAME_BYTES, 'x');
    // The protocol counts every byte before LF, including the optional CR.
    for (int delta : { -1, 0, 1 }) {
        const auto payload = QByteArray("{}").leftJustified(limit.size() + delta, ' ');
        for (bool split : { false, true }) {
            records.clear();
            if (!framer.feed(payload + "\n", collect) || !framer.feed(payload, collect) ||
                !(split ? framer.feed("\r", collect) && framer.feed("\n", collect) : framer.feed("\r\n", collect)) ||
                !framer.feed("ok\n", collect) ||
                records != QList<QByteArray> { delta <= 0 ? payload : QByteArray {}, delta < 0 ? payload : QByteArray {}, "ok" }) {
                return false;
            }
        }
    }
    records.clear();
    const QByteArray joined("one\ntwo\r\n");
    if (!framer.feed(joined, [&](QByteArrayView frame) {
            const auto offset = records.isEmpty() ? 0 : 4;
            return frame.data() == joined.constData() + offset && collect(frame);
        }) || records != QList<QByteArray> { "one", "two" }) {
        return false;
    }
    records.clear();
    treemcp::Framer interrupted;
    if (interrupted.feed(
            "first\nsecond\n",
            [&](QByteArrayView frame) {
                records.append(frame.toByteArray());
                return false;
            }) ||
        records != QList<QByteArray> { "first" })
    {
        return false;
    }
    records.clear();
    return framer.feed("one\ntw", collect) && framer.feed("o\r\n", collect) && framer.feed(limit, collect) &&
        framer.feed("\n", collect) && framer.feed(limit, collect) && framer.feed("x", collect) &&
        framer.feed("bad\nok\n{\r}\npartial", collect) && framer.finish(collect) && framer.finish(collect) &&
        records == QList<QByteArray> { "one", "two", limit, "", "ok", "", "" };
}

bool checkError(const QByteArray& frame, int code)
{
    const auto decoded = treemcp::JsonRpc::decode(frame);
    const auto* reply = std::get_if<QJsonObject>(&decoded);
    return reply != nullptr && reply->value("error").toObject().value("code").toInt() == code;
}

bool checkBounds()
{
    using namespace treemcp::JsonRpc;
    const auto request = [](const QByteArray& id, const QByteArray& params) {
        return R"({"jsonrpc":"2.0","method":"ping","id":)" + id + R"(,"params":)" + params + '}';
    };
    const auto rejected = [&](const QByteArray& frame, const QJsonValue& expectedId) {
        const auto decoded = decode(frame);
        const auto* reply = std::get_if<QJsonObject>(&decoded);
        return reply && reply->value("id") == expectedId && reply->value("error").toObject().value("code") == -32600;
    };
    const QByteArray id = QString(512, QChar(0xe9)).toUtf8();
    const auto cancel = [](const QByteArray& target) {
        return decode(R"({"jsonrpc":"2.0","method":"notifications/cancelled","params":{"requestId":)" + target + "}}");
    };
    if (!std::holds_alternative<Request>(cancel("-9223372036854775808")) ||
        !std::holds_alternative<Request>(cancel('"' + id + '"')) ||
        !std::holds_alternative<std::monostate>(cancel("-9223372036854775809")) ||
        !std::holds_alternative<std::monostate>(cancel("1.0")) ||
        !std::holds_alternative<std::monostate>(cancel('"' + id + "x\"")))
    {
        return false;
    }
    const auto stringId = decode(request('"' + id + '"', "{}"));
    const auto* accepted = std::get_if<Request>(&stringId);
    if (!accepted || accepted->id.toString().toUtf8() != id ||
        !rejected(request('"' + id + "x\"", "{}"), QJsonValue::Undefined) ||
        !rejected(request("9223372036854775808", "{}"), QJsonValue::Undefined))
    {
        return false;
    }
    QJsonObject members;
    for (int i = 0; i < 1024; ++i) {
        members.insert(QString::number(i), i);
    }
    const auto wide = decode(request("7", QJsonDocument(members).toJson(QJsonDocument::Compact)));
    const auto* full = std::get_if<Request>(&wide);
    if (!full || full->params != members) {
        return false;
    }
    members.insert("extra", true);
    const auto nested = [&](int arrays) {
        return request("7", QByteArray(arrays, '[') + "null" + QByteArray(arrays, ']'));
    };
    // The root, its four keys, and their four values use nine slots.
    QByteArray array = '[' + QByteArray("0,").repeated(65536 - 10) + "0]";
    const auto boundary = request("7", array);
    array.insert(1, "0,");
    const auto oversized = request("7", array);
    if (!std::holds_alternative<Request>(decode(boundary)) || !decodeObject(boundary) || !rejected(oversized, 7) ||
        decodeObject(oversized))
    {
        return false;
    }
    return rejected(request("7", QJsonDocument(members).toJson(QJsonDocument::Compact)), 7) &&
        std::holds_alternative<Request>(decode(nested(63))) && rejected(nested(64), 7) &&
        rejected(R"({"jsonrpc":"2.0","id":7,"params":{}})", 7) &&
        rejected(R"({"jsonrpc":"2.0","id":7,"result":{},"error":{"code":1,"message":"error"}})", 7) &&
        rejected(R"({"jsonrpc":"2.0","id":7,"method":"ping","result":{}})", 7) &&
        std::holds_alternative<std::monostate>(
               decode(R"({"jsonrpc":"2.0","error":{"code":-32700,"message":"Parse error"}})")) &&
        rejected(
            R"({"jsonrpc":"2.0","id":null,"error":{"code":-32700,"message":"Parse error"}})",
            QJsonValue::Undefined) &&
        std::holds_alternative<std::monostate>(
               decode(R"({"jsonrpc":"2.0","id":7,"error":{"code":1,"message":"error"}})"));
}

} // namespace

int main()
{
    using namespace treemcp::JsonRpc;
    // This executable links the core without embedding any tool descriptors.
    const treemcp::Tools::Catalog catalog;
    const auto failure = catalog.list(1, {});
    if (failure.value("error").toObject().value("code") != -32603 ||
        catalog.call(1, { { "name", "languages" } }, {}) != failure)
    {
        return 1;
    }
    if (!checkFrames() || !checkBounds() || !checkError("true", -32600) || !checkError("[]", -32600) ||
        !checkError(R"({"jsonrpc":"2.0","id":null,"method":"ping"})", -32600) ||
        !checkError(R"({"jsonrpc":"2.0","id":1.25,"method":"ping"})", -32600) ||
        !checkError(R"({"jsonrpc":"2.0","id":1,"\u0069d":2,"method":"ping"})", -32600) ||
        !checkError(R"({"method":"\x"})", -32700) || !checkError("{\"method\":\"\xff\"}", -32700) ||
        !checkError("{}{}", -32700) || !checkError("[1,]", -32700))
    {
        qCritical() << "Frame or JSON-RPC validation failed";
        return 1;
    }
    const auto decoded = decode(R"({"jsonrpc":"2.0","id":9223372036854775807,"method":"ping"})");
    const auto* request = std::get_if<Request>(&decoded);
    if (request == nullptr || !QJsonDocument(success(request->id, {})).toJson().contains("9223372036854775807")) {
        qCritical() << "Integer ID lost precision";
        return 1;
    }
    const auto unicode = decode(R"({"jsonrpc":"2.0","id":"\ufeff\u0000\ud83d\ude80","method":"ping"})");
    const auto* unicodeRequest = std::get_if<Request>(&unicode);
    if (unicodeRequest == nullptr || unicodeRequest->id.toString() != QStringLiteral("\uFEFF\0\U0001F680")) {
        qCritical() << "Unicode ID changed during decoding";
        return 1;
    }
    return 0;
}
