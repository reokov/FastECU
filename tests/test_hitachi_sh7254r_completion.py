#!/usr/bin/env python3
"""Replay long-running Hitachi programming responses without an ECU."""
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
#include <vector>
using namespace HitachiSh7254rReply;
using Frame=std::string;
static Frame reply(std::initializer_list<unsigned> v) {
    Frame f={0,0,7,char(0xE8)};
    for(auto b:v) f.push_back(char(b));
    return f;
}
struct Fake {
    std::deque<std::pair<int,Frame>> events;
    int now=0;
    std::vector<int> waits;
    Frame read(int ms) {
        assert(ms>0 && ms<=2000); waits.push_back(ms);
        if(events.empty()) {now+=ms;return {};}
        auto &next=events.front();
        if(next.first>ms) {next.first-=ms;now+=ms;return {};}
        now+=next.first;auto f=next.second;events.pop_front();return f;
    }
    Result run(Frame &f,int routine=1,int deadline=5000) {
        return waitCompletion(f,0x31,{0x71,1,2,uint8_t(routine)},deadline,2000,
            [&](int ms){return read(ms);},[&]{return now;});
    }
};
int main() {
    int n=0; auto check=[&](bool ok){assert(ok);++n;};
    Frame out;
    const auto erased=reply({0x71,1,2,1});
    const auto verified=reply({0x71,1,2,2});
    const auto pending=reply({0x7F,0x31,0x78});
    const auto refused=reply({0x7F,0x31,0x22});
    auto foreign=erased;foreign[3]=char(0xE9);
    Fake first{{{10,erased}}};check(first.run(out)==Result::Positive && first.waits.size()==1);
    Fake delayed{{{4300,erased}}};check(delayed.run(out)==Result::Positive && delayed.now==4300);
    Fake busy{{{100,pending},{3300,erased}}};check(busy.run(out)==Result::Positive && busy.now==3400);
    Fake wrongRoutine{{{10,verified}}};check(wrongRoutine.run(out)==Result::Invalid);
    Fake wrongErase{{{10,erased}}};check(wrongErase.run(out,2)==Result::Invalid);
    Fake verify{{{10,verified}}};check(verify.run(out,2)==Result::Positive);
    Fake truncated{{{10,reply({0x71,1,2})}}};check(truncated.run(out)==Result::Invalid);
    Fake negative{{{10,refused},{20,erased}}};check(negative.run(out)==Result::Negative && negative.events.size()==1);
    Fake wrongPending{{{10,reply({0x7F,0x23,0x78})}}};check(wrongPending.run(out)==Result::Invalid);
    Fake other{{{10,foreign},{10,erased}}};check(other.run(out)==Result::Positive);
    Fake silence{};check(silence.run(out)==Result::Timeout && silence.now==5000 && silence.waits.back()==1000);
    Fake repeated{{{100,pending},{3000,pending},{3000,erased}}};check(repeated.run(out)==Result::Timeout && repeated.now==5000);
    Fake late{{{5001,erased}}};check(late.run(out)==Result::Timeout && late.now==5000);
    std::cout << "PASS " << n << " Hitachi completion assertions\n";
}
'''
with tempfile.TemporaryDirectory() as directory:
    directory = Path(directory)
    cpp = directory / 'test.cpp'
    executable = directory / 'test'
    cpp.write_text(PROGRAM, encoding='utf-8')
    subprocess.run(['g++', '-std=c++14', '-Wall', '-Wextra', '-Werror',
                    '-Wno-missing-field-initializers', '-fsanitize=undefined',
                    '-fno-sanitize-recover=all', '-I', str(ROOT), str(cpp), '-o', str(executable)], check=True)
    subprocess.run([str(executable)], check=True)
