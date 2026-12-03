#!/usr/bin/env python3
"""Compile production Hitachi response validation with a deterministic transport double."""
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PROGRAM = r'''
#include "modules/ecu/hitachi_sh7254r_reply.h"
#include <cassert>
#include <deque>
#include <iostream>
#include <string>
#include <utility>
#include <vector>
using namespace HitachiSh7254rReply;
using Frame = std::string;
static Frame bytes(std::initializer_list<unsigned> v) {
    Frame f; for (unsigned b : v) f.push_back(char(b)); return f;
}
static Frame reply(std::initializer_list<unsigned> v) {
    return bytes({0,0,7,0xE8}) + bytes(v);
}
struct Fake {
    std::deque<std::pair<int, Frame>> frames;
    int now = 0;
    int cancelAt = -1;
    std::vector<int> waits;
    Frame read(int ms) {
        assert(ms > 0);
        waits.push_back(ms);
        if (frames.empty() || frames.front().first > ms) { now += ms; return {}; }
        auto item = frames.front(); frames.pop_front(); now += item.first; return item.second;
    }
    Result run(Frame &out) {
        return wait(out, 0x23, {0x63}, 9, 2000, 10000,
                    [&](int ms){return read(ms);}, [&]{return now;},
                    [&]{return cancelAt >= 0 && now >= cancelAt;});
    }
};
int main() {
    int n = 0;
    auto check = [&](bool ok){assert(ok); ++n;};
    const auto good = reply({0x63,1,2,3,4});
    const auto busy = reply({0x7F,0x23,0x78});
    const auto denied = reply({0x7F,0x23,0x22});
    auto foreign = good; foreign[3] = char(0xE9);
    check(classify(good,0x23,{0x63},9)==Result::Positive);
    check(classify(good,0x23,{0x63},10)==Result::Invalid);
    check(classify(good,0x23,{0x63},8)==Result::Invalid);
    check(classify(good,0x23,{0x64})==Result::Invalid);
    check(classify(foreign,0x23,{0x63})==Result::Foreign);
    check(classify(bytes({0,0,7}),0x23,{0x63})==Result::Invalid);
    check(classify(reply({}),0x23,{0x63})==Result::Invalid);
    check(classify(busy,0x23,{0x63})==Result::Pending);
    check(classify(busy,0x31,{0x71})==Result::Invalid);
    check(classify(denied,0x23,{0x63})==Result::Negative);
    check(classify(reply({0x7F,0x23}),0x23,{0x63})==Result::Invalid);
    check(classify(reply({0x50,3,0,20}),0x10,{0x50,3})==Result::Positive);
    check(classify(reply({0x50,1}),0x10,{0x50,3})==Result::Invalid);
    check(classify(reply({0x71,1,2,1}),0x31,{0x71,1,2,2})==Result::Invalid);
    check(classify(reply({0x71,1,2,2}),0x31,{0x71,1,2,2})==Result::Positive);
    Frame out;
    Fake direct{{{10,good}}}; check(direct.run(out)==Result::Positive && out==good);
    Fake pending{{{10,busy},{3000,good}}}; check(pending.run(out)==Result::Positive && pending.now==3010);
    Fake repeated{{{10,busy},{6000,busy},{5000,good}}};
    check(repeated.run(out)==Result::Timeout && repeated.now==10010);
    Fake stale{{{100,foreign},{100,good}}}; check(stale.run(out)==Result::Positive && stale.waits[1]==1900);
    Fake silence{}; check(silence.run(out)==Result::Timeout && silence.now==2000);
    Fake negative{{{10,denied},{10,good}}}; check(negative.run(out)==Result::Negative && negative.frames.size()==1);
    Fake bad{{{10,good.substr(0,8)}}}; check(bad.run(out)==Result::Invalid);
    Fake cancelled{{{10,good}}}; cancelled.cancelAt=0;
    check(cancelled.run(out)==Result::Cancelled && cancelled.waits.empty());
    Fake cancelledPending{{{10,busy},{100,good}}}; cancelledPending.cancelAt=50;
    check(cancelledPending.run(out)==Result::Cancelled);
    Fake foreignOnly{{{100,foreign}}}; check(foreignOnly.run(out)==Result::Timeout && foreignOnly.now==2000);
    std::cout << "PASS " << n << " Hitachi response and bounded wait assertions\n";
}
'''
with tempfile.TemporaryDirectory() as directory:
    directory = Path(directory)
    source = directory / 'test.cpp'
    executable = directory / 'test'
    source.write_text(PROGRAM, encoding='utf-8')
    subprocess.run(['g++', '-std=c++14', '-Wall', '-Wextra', '-Werror',
                    '-Wno-missing-field-initializers', '-fsanitize=undefined',
                    '-fno-sanitize-recover=all', '-I', str(ROOT), str(source), '-o', str(executable)], check=True)
    subprocess.run([str(executable)], check=True)
