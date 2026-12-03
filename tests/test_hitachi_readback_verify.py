#!/usr/bin/env python3
"""Compile the production byte-comparison helper; use synthetic images only."""
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PROGRAM = r'''
#include "modules/ecu/hitachi_readback_verify.h"
#include <cassert>
#include <iostream>
#include <string>
#include <utility>
#include <vector>
using namespace HitachiReadbackVerify;
int main() {
    int n = 0;
    auto check = [&](bool ok) { assert(ok); ++n; };
    for (const auto &g : std::vector<std::pair<std::size_t,std::size_t>>{
             {0x180000,0x8000},{0x200000,0x6000},{0x280000,0x6000}}) {
        const auto size=g.first,start=g.second;
        std::string expected(size,'\x5a'), actual=expected;
        auto run=[&]{ return compare(expected.data(),expected.size(),actual.data(),actual.size(),size,start); };
        auto r=run();
        check(r.state==State::FullMatch && r.checked==size && r.applicationDifferences==0 && r.excludedDifferences==0);
        check(r.firstApplicationDifference==noOffset && r.firstExcludedDifference==noOffset);
        actual[0]='\x00'; actual[start-1]='\xff';
        r=run(); check(r.state==State::ApplicationMatch && r.excludedDifferences==2 && r.applicationDifferences==0 && r.firstExcludedDifference==0);
        actual[start]='\x01'; actual[size-1]='\x02';
        r=run(); check(r.state==State::Mismatch && r.applicationDifferences==2 && r.excludedDifferences==2 && r.firstApplicationDifference==start);
        check(expected==std::string(size,'\x5a'));
        actual=expected; actual[size-1]='\x00';
        r=run();check(r.state==State::Mismatch && r.firstApplicationDifference==size-1 && r.applicationDifferences==1);
        actual.pop_back();r=run();check(r.state==State::Invalid && r.checked==0);
        actual=expected;actual.push_back('X');check(run().state==State::Invalid);
        actual=expected;expected.pop_back();check(run().state==State::Invalid);
    }
    char v='x';
    check(compare(nullptr,0,&v,1,1,0).state==State::Invalid);
    check(compare(&v,1,nullptr,0,1,0).state==State::Invalid);
    check(compare(&v,1,&v,1,1,0).state==State::Invalid);
    check(compare(&v,0x180000,&v,0x180000,0x180000,0x6000).state==State::Invalid);
    check(compare(&v,0x280000,&v,0x280000,0x280000,0x8000).state==State::Invalid);
    std::cout << "PASS " << n << " Hitachi readback comparison assertions\n";
}
'''
with tempfile.TemporaryDirectory() as directory:
    directory = Path(directory)
    cpp = directory / 'test.cpp'
    executable = directory / 'test'
    cpp.write_text(PROGRAM, encoding='utf-8')
    subprocess.run(['g++','-std=c++11','-Wall','-Wextra','-Werror','-fsanitize=undefined',
                    '-fno-sanitize-recover=all','-I',str(ROOT),str(cpp),'-o',str(executable)],check=True)
    subprocess.run([str(executable)],check=True)
