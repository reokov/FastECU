#ifndef HITACHI_READBACK_VERIFY_H
#define HITACHI_READBACK_VERIFY_H

#include <cstddef>

namespace HitachiReadbackVerify
{
constexpr std::size_t noOffset = static_cast<std::size_t>(-1);
enum class State { Invalid, FullMatch, ApplicationMatch, Mismatch };
struct Report
{
    State state = State::Invalid;
    std::size_t checked = 0;
    std::size_t applicationDifferences = 0;
    std::size_t excludedDifferences = 0;
    std::size_t firstApplicationDifference = noOffset;
    std::size_t firstExcludedDifference = noOffset;
};

// Geometry is for comparison only. In particular, accepting the SH7059
// geometry here does not authorize or implement a diagnostic operation.
inline bool supportedGeometry(std::size_t size, std::size_t start)
{
    return (size == 0x180000 && start == 0x8000) ||
           ((size == 0x200000 || size == 0x280000) && start == 0x6000);
}

// Compare two complete, unmodified images of the explicitly selected model.
// A match of the application window is not a full-ROM match.
inline Report compare(const char *reference, std::size_t referenceSize,
                      const char *readback, std::size_t readbackSize,
                      std::size_t modelSize, std::size_t applicationStart)
{
    Report report;
    if (!reference || !readback || referenceSize != modelSize ||
        readbackSize != modelSize || !supportedGeometry(modelSize, applicationStart))
        return report;
    for (std::size_t i = 0; i < modelSize; ++i)
    {
        if (reference[i] == readback[i]) continue;
        if (i < applicationStart)
        {
            if (report.excludedDifferences++ == 0) report.firstExcludedDifference = i;
        }
        else
        {
            if (report.applicationDifferences++ == 0) report.firstApplicationDifference = i;
        }
    }
    report.checked = modelSize;
    report.state = report.applicationDifferences ? State::Mismatch :
                   report.excludedDifferences ? State::ApplicationMatch : State::FullMatch;
    return report;
}
} // namespace HitachiReadbackVerify

#endif
