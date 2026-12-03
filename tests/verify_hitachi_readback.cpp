// Offline bytewise verification of a reference BIN and an independent readback.
#include "../modules/ecu/hitachi_readback_verify.h"
#include <fstream>
#include <iostream>
#include <string>

namespace
{
bool load(const char *path, std::size_t size, std::string &data)
{
    std::ifstream in(path, std::ios::binary | std::ios::ate);
    if (!in || in.tellg() != static_cast<std::streamoff>(size)) return false;
    in.seekg(0);
    data.resize(size);
    if (!in.read(&data[0], static_cast<std::streamsize>(size))) return false;
    return in.peek() == std::char_traits<char>::eof() && !in.bad();
}
}

int main(int argc, char **argv)
{
    using namespace HitachiReadbackVerify;
    if (argc != 4)
    {
        std::cerr << "Usage: verify_hitachi_readback SH7059|SH72543R|SH72544R reference.bin readback.bin\n";
        return 2;
    }
    const std::string model(argv[1]);
    const std::size_t size = model == "SH7059" ? 0x180000 : model == "SH72543R" ? 0x200000 :
                             model == "SH72544R" ? 0x280000 : 0;
    const std::size_t start = model == "SH7059" ? 0x8000 : 0x6000;
    std::string reference, readback;
    if (!supportedGeometry(size, start) || !load(argv[2], size, reference) || !load(argv[3], size, readback))
    {
        std::cerr << "INVALID: unsupported model, unavailable file or incorrect image size\n";
        return 2;
    }
    const Report r = compare(reference.data(), reference.size(), readback.data(), readback.size(), size, start);
    std::cout << "Checked bytes: " << r.checked << "\nApplication differences: " << r.applicationDifferences
              << "\nExcluded differences: " << r.excludedDifferences << '\n';
    if (r.firstApplicationDifference != noOffset)
        std::cout << "First application difference: 0x" << std::hex << r.firstApplicationDifference << std::dec << '\n';
    if (r.firstExcludedDifference != noOffset)
        std::cout << "First excluded difference: 0x" << std::hex << r.firstExcludedDifference << std::dec << '\n';
    switch (r.state)
    {
    case State::FullMatch:
        std::cout << "FULL_MATCH (selected image range only; not a boot or identity check)\n";
        return 0;
    case State::ApplicationMatch:
        std::cout << "APPLICATION_MATCH_ONLY (not a full image match)\n";
        return 3;
    case State::Mismatch:
        std::cout << "APPLICATION_MISMATCH\n";
        return 1;
    default:
        std::cout << "INVALID\n";
        return 2;
    }
}
