#include "Framer.hpp"

namespace treemcp {

bool Framer::feed(QByteArrayView chunk, const Receiver& receive)
{
    Q_ASSERT(receive != nullptr);
    while (!chunk.isEmpty()) {
        const qsizetype newline = chunk.indexOf('\n');
        const qsizetype count = newline < 0 ? chunk.size() : newline;
        if (count > MAX_FRAME_BYTES - pending.size()) {
            pending.clear();
            discarding = true;
        }
        // The receiver consumes the view synchronously. Only split records need storage.
        const bool whole = newline >= 0 && !discarding && pending.isEmpty();
        if (!discarding && !whole) {
            pending.append(chunk.data(), count);
        }
        if (newline < 0) {
            break;
        }
        auto record = whole ? chunk.first(count) : QByteArrayView(pending);
        if (record.endsWith('\r')) {
            record.chop(1);
        }
        if (!receive(record.contains('\r') ? QByteArrayView {} : record)) {
            return false;
        }
        pending.clear();
        discarding = false;
        chunk = chunk.sliced(newline + 1);
    }
    return true;
}

bool Framer::finish(const Receiver& receive)
{
    Q_ASSERT(receive != nullptr);
    const bool partial = discarding || !pending.isEmpty();
    pending.clear();
    discarding = false;
    return !partial || receive({});
}

} // namespace treemcp
