#ifndef HITACHI_SH7254R_REPLY_H
#define HITACHI_SH7254R_REPLY_H

#include <cstddef>
#include <cstdint>
#include <initializer_list>

namespace HitachiSh7254rReply
{
enum class Result { Positive, Pending, Negative, Foreign, Invalid, Timeout, Cancelled, TransportError };

// J2534 ISO15765 frames carry a four-byte CAN identifier before the payload.
// A positive response must match the complete expected prefix, not just its SID.
template <typename Frame>
Result classify(const Frame &frame, uint8_t service,
                std::initializer_list<uint8_t> positive, std::size_t exactSize = 0)
{
    const auto size = static_cast<std::size_t>(frame.size());
    if (size < 4) return Result::Invalid;
    if (uint8_t(frame.at(0)) != 0 || uint8_t(frame.at(1)) != 0 ||
        uint8_t(frame.at(2)) != 7 || uint8_t(frame.at(3)) != 0xE8)
        return Result::Foreign;
    if (size < 5) return Result::Invalid;
    if (uint8_t(frame.at(4)) == 0x7F) {
        if (size < 7 || uint8_t(frame.at(5)) != service) return Result::Invalid;
        return uint8_t(frame.at(6)) == 0x78 ? Result::Pending : Result::Negative;
    }
    if (size < 4 + positive.size() || (exactSize && size != exactSize))
        return Result::Invalid;
    int i = 4;
    for (const auto value : positive)
        if (uint8_t(frame.at(i++)) != value) return Result::Invalid;
    return Result::Positive;
}

// elapsed() is a monotonic millisecond clock starting at zero. A matching
// Response Pending starts one bounded additional wait; further pending frames
// cannot extend it. No request is retransmitted here.
template <typename Frame, typename Read, typename Elapsed, typename Cancelled>
Result wait(Frame &frame, uint8_t service, std::initializer_list<uint8_t> positive,
            std::size_t exactSize, int answerMs, int pendingMs,
            Read read, Elapsed elapsed, Cancelled cancelled)
{
    int64_t deadline = answerMs;
    bool pending = false;
    for (;;) {
        if (cancelled()) return Result::Cancelled;
        const int64_t remaining = deadline - elapsed();
        if (remaining <= 0) return Result::Timeout;
        frame = read(static_cast<int>(remaining));
        if (cancelled()) return Result::Cancelled;
        if (frame.size() == 0) return Result::Timeout;
        const auto result = classify(frame, service, positive, exactSize);
        if (result == Result::Foreign) continue;
        if (result != Result::Pending) return result;
        if (!pending) {
            pending = true;
            deadline = elapsed() + pendingMs;
        }
    }
}
// A long-running programming operation may be silent before its final reply.
// Poll under a fixed overall deadline; neither silence nor pending nor a
// foreign frame restarts that deadline. Never send or resend from this helper.
template <typename Frame, typename Read, typename Elapsed>
Result waitCompletion(Frame &frame, uint8_t service,
                      std::initializer_list<uint8_t> positive,
                      int totalMs, int pollMs, Read read, Elapsed elapsed)
{
    for (;;) {
        const int64_t remaining = totalMs - elapsed();
        if (remaining <= 0 || pollMs <= 0) return Result::Timeout;
        frame = read(static_cast<int>(remaining < pollMs ? remaining : pollMs));
        if (frame.size() == 0) continue;
        const auto result = classify(frame, service, positive);
        if (result == Result::Foreign || result == Result::Pending) continue;
        return result;
    }
}
} // namespace HitachiSh7254rReply

#endif
