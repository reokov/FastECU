#!/usr/bin/env python3
"""Compile the production Hitachi read transaction against Qt/transport doubles.

No adapter, physical ECU, GUI or real SecurityAccess calculation is exercised.
"""
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT / 'modules/ecu/flash_ecu_subaru_hitachi_sh72543r_can.cpp').read_text()
start = source.index('bool FlashEcuSubaruHitachiSH72543rCan::send_checked_frame(')
end = source.find('/*\n * Write memory', start)
methods = source[start:end if end >= 0 else len(source)]
STUB = r'''
#include "modules/ecu/hitachi_sh7254r_reply.h"
#include "modules/ecu/hitachi_readback_verify.h"
#include <cassert>
#include <cstdlib>
#include <iostream>
#include <string>
#include <vector>
using std::uint8_t; using std::uint16_t; using std::uint32_t;
#define emit
#define STATUS_SUCCESS 0
#define STATUS_ERROR 1
struct QByteArray {
    std::string b;
    static QByteArray fromHex(const char *s) {
        QByteArray a; std::string v(s); assert(v.size()%2==0);
        for (size_t i=0;i<v.size();i+=2) a.b.push_back(char(std::stoi(v.substr(i,2),nullptr,16)));
        return a;
    }
    int size() const { return int(b.size()); }
    const char *constData() const { return b.data(); }
    char at(int i) const { return b.at(i); }
    char &operator[](int i) { return b.at(i); }
    QByteArray mid(int from, int count=-1) const { return {b.substr(from,count<0?std::string::npos:size_t(count))}; }
    void append(const QByteArray &o) { b+=o.b; }
    void reserve(int n) { b.reserve(n); }
};
struct QString {
    QString(const char *) {}
    template<class... T> QString arg(T...) const { return *this; }
};
static char QLatin1Char(char c) { return c; }
static int64_t clockMs=0;
struct QElapsedTimer {
    int64_t since=0;
    void start() { since=clockMs; }
    int64_t elapsed() const { return clockMs-since; }
    int64_t restart() { auto e=elapsed(); start(); return e; }
};
struct Block { uint32_t start, len; };
struct Device { uint32_t romsize, numblocks; const Block *fblocks; };
static const Block blocks2[]={{0,0x6000},{0x6000,0x1FA000}};
static const Block blocks25[]={{0,0x6000},{0x6000,0x27A000}};
static const Device flashdevices[]={{0x200000,2,blocks2},{0x280000,2,blocks25}};
struct Cal { QByteArray FullRomData; };
static QByteArray reply(const char *hex) { return QByteArray::fromHex(hex); }
struct FakeSerial {
    enum Fault { None, SessionDenied, ShortSeed, KeyDenied, ShortPage, LongPage,
                 WrongService, ForeignOnly, SendFailure, CancelRead, CleanupTimeout,
                 Pending, ForeignThenGood } fault=None;
    bool direct=true, open=true;
    bool *cancel=nullptr;
    std::vector<QByteArray> sent;
    int reads=0, legacySends=0, pageReads=0, perRequest=0;
    bool is_serial_port_open() { return open; }
    bool isDirectConnection() { return direct; }
    bool write_serial_frame_checked(const QByteArray &frame) {
        sent.push_back(frame); perRequest=0;
        return !(fault==SendFailure && uint8_t(frame.at(4))==0x23);
    }
    QByteArray write_serial_data_echo_check(const QByteArray &frame) {
        ++legacySends; write_serial_frame_checked(frame); return {};
    }
    QByteArray read_serial_data(uint16_t ms) {
        assert(!sent.empty()); ++reads; ++perRequest; clockMs+=10;
        const auto &f=sent.back();
        const auto service=uint8_t(f.at(4));
        if (service==0x10) {
            if (uint8_t(f.at(5))==1) {
                if (fault==CleanupTimeout) { clockMs+=ms; return {}; }
                return reply("000007E85001");
            }
            return fault==SessionDenied?reply("000007E87F1022"):reply("000007E85003");
        }
        if (service==0x27) {
            if (uint8_t(f.at(5))==1)
                return fault==ShortSeed?reply("000007E86701AB"):reply("000007E8670101020304");
            return fault==KeyDenied?reply("000007E87F2735"):reply("000007E86702");
        }
        assert(service==0x23 && f.size()==12);
        uint32_t addr=(uint32_t(uint8_t(f.at(7)))<<16)|(uint32_t(uint8_t(f.at(8)))<<8)|uint8_t(f.at(9));
        assert(addr==uint32_t(pageReads)*0x400);
        if (addr==0 && perRequest==1) {
            if (fault==Pending) return reply("000007E87F2378");
            if (fault==ForeignThenGood) return reply("000007E963");
        }
        if (fault==Pending && addr==0 && perRequest==2) { assert(ms==10000); clockMs+=3000; }
        if (fault==ForeignOnly) {
            if (perRequest==1) return reply("000007E963");
            clockMs+=ms; return {};
        }
        if (fault==CancelRead && addr==0x400) *cancel=true;
        QByteArray result=reply("000007E863");
        result.b+=std::string(0x400,char(pageReads&0xFF));
        ++pageReads;
        if (addr==0x400) {
            if (fault==ShortPage) result.b.pop_back();
            if (fault==LongPage) result.b.push_back(0);
            if (fault==WrongService) result[4]=char(0x64);
        }
        return result;
    }
};
struct FlashEcuSubaruHitachiSH72543rCan {
    Cal cal; Cal *ecuCalDef=&cal; FakeSerial port; FakeSerial *serial=&port;
    bool kill_process=false, kernel_alive=false, read_cleanup_ok=true, cancelAtEnd=false;
    bool verify_readback_requested=false;
    QByteArray readback_reference;
    HitachiReadbackVerify::Report readback_report;
    int mcu_type_index=0, read_timeout_ms=2000, read_pending_ms=10000;
    int progress=0, warnings=0, seedCalls=0;
    FlashEcuSubaruHitachiSH72543rCan() { clockMs=0; port.cancel=&kill_process; }
    template<class T> void LOG_E(T,bool,bool) {}
    template<class T> void LOG_I(T,bool,bool) {}
    template<class T> void LOG_W(T,bool,bool) { ++warnings; }
    void delay(int ms) { clockMs+=ms; }
    void set_progressbar_value(int p) { progress=p; if(cancelAtEnd&&p==100) kill_process=true; }
    QByteArray generate_can_seed_key(const QByteArray &seed) { assert(seed.size()==4); ++seedCalls; return reply("01020304"); }
    bool send_checked_frame(const QByteArray &,bool=false);
    bool read_exchange(const QByteArray &,QByteArray &,uint8_t,std::initializer_list<uint8_t>,int=0,int=0,bool=false);
    bool finish_read_session();
    int read_mem(uint32_t,uint32_t);
    int read_image(uint32_t,QByteArray &);
};
'''
CASES = r'''
static bool cleanup(const FlashEcuSubaruHitachiSH72543rCan &d) {
    return !d.port.sent.empty() && d.port.sent.back().b==reply("000007E01001").b;
}
static void full(int model,FakeSerial::Fault fault=FakeSerial::None,bool direct=true) {
    FlashEcuSubaruHitachiSH72543rCan d;
    d.mcu_type_index=model; d.port.fault=fault; d.port.direct=direct;
    const auto size=flashdevices[model].romsize;
    assert(d.read_mem(0,size)==STATUS_SUCCESS);
    assert(d.cal.FullRomData.size()==int(size));
    assert(d.port.pageReads==int(size/0x400));
    assert(d.port.sent.size()==size/0x400+4);
    assert(d.progress==100 && d.seedCalls==1 && cleanup(d));
    for(uint32_t i=0;i<size;++i) assert(uint8_t(d.cal.FullRomData.at(i))==uint8_t((i/0x400)&0xFF));
    assert(d.read_cleanup_ok==(fault!=FakeSerial::CleanupTimeout));
    if(fault==FakeSerial::CleanupTimeout) assert(d.warnings==1);
    if(!direct) assert(d.port.legacySends==int(d.port.sent.size()));
}
int main() {
    int n=0;
    full(0); ++n; full(1); ++n;
    full(0,FakeSerial::Pending); ++n;
    full(0,FakeSerial::ForeignThenGood); ++n;
    full(1,FakeSerial::CleanupTimeout); ++n;
    full(0,FakeSerial::None,false); ++n;
    for(auto fault:{FakeSerial::SessionDenied,FakeSerial::ShortSeed,FakeSerial::KeyDenied,
                   FakeSerial::ShortPage,FakeSerial::LongPage,FakeSerial::WrongService,
                   FakeSerial::ForeignOnly,FakeSerial::SendFailure,FakeSerial::CancelRead}) {
        FlashEcuSubaruHitachiSH72543rCan d; d.port.fault=fault;
        assert(d.read_mem(0,0x200000)==STATUS_ERROR);
        assert(d.cal.FullRomData.size()==0 && cleanup(d));
        if(fault==FakeSerial::SessionDenied) assert(d.port.sent.size()==2 && d.seedCalls==0);
        if(fault==FakeSerial::ShortSeed) assert(d.port.sent.size()==3 && d.seedCalls==0);
        if(fault==FakeSerial::KeyDenied) assert(d.port.sent.size()==4 && d.port.pageReads==0);
        if(fault==FakeSerial::SendFailure) assert(d.port.pageReads==0);
        ++n;
    }
    {
        FlashEcuSubaruHitachiSH72543rCan d; d.cancelAtEnd=true;
        assert(d.read_mem(0,0x200000)==STATUS_ERROR && d.cal.FullRomData.size()==0 && cleanup(d)); ++n;
    }
    for(int mode=0;mode<4;++mode) {
        FlashEcuSubaruHitachiSH72543rCan d;
        d.kernel_alive=mode==0; d.kill_process=mode==1;
        assert(d.read_mem(mode==2?1:0,mode==3?0x280000:0x200000)==STATUS_ERROR);
        assert(d.port.sent.empty() && d.cal.FullRomData.size()==0); ++n;
    }
    // Exercise the new production compare call on independent synthetic reads.
    using VerifyState = HitachiReadbackVerify::State;
    for (int model=0;model<2;++model) {
        const auto size=flashdevices[model].romsize;
        for (int mode=0;mode<7;++mode) {
            FlashEcuSubaruHitachiSH72543rCan d;
            d.mcu_type_index=model; d.verify_readback_requested=true;
            d.readback_reference.b.resize(size);
            for (uint32_t i=0;i<size;++i) d.readback_reference.b[i]=char((i/0x400)&0xFF);
            if (mode==1) d.readback_reference.b[0]='X';
            if (mode==2) d.readback_reference.b[size-1]='X';
            if (mode==3) d.readback_reference.b.pop_back();
            if (mode==4) d.port.fault=FakeSerial::ShortPage;
            if (mode==5) d.port.fault=FakeSerial::CleanupTimeout;
            if (mode==6) d.cancelAtEnd=true;
            // A stale successful report must not survive a failed read.
            d.readback_report.state=VerifyState::FullMatch;
            const auto reference=d.readback_reference.b;
            const int rc=d.read_mem(0,size);
            const bool readOk=mode!=4&&mode!=6;
            assert(rc==(readOk?STATUS_SUCCESS:STATUS_ERROR));
            assert(d.readback_reference.b==reference);
            assert(d.readback_report.state==
                (mode==0||mode==5?VerifyState::FullMatch:mode==1?VerifyState::ApplicationMatch:
                 mode==2?VerifyState::Mismatch:VerifyState::Invalid));
            assert(d.read_cleanup_ok==(mode!=5));
            if(readOk) assert(d.cal.FullRomData.size()==int(size));
            else assert(d.cal.FullRomData.size()==0);
            ++n;
        }
    }
    std::cout << "PASS " << n << " Hitachi production read transaction scenarios\n";
}
'''
with tempfile.TemporaryDirectory() as directory:
    directory = Path(directory)
    cpp = directory / 'test.cpp'
    executable = directory / 'test'
    cpp.write_text(STUB + methods + CASES, encoding='utf-8')
    subprocess.run(['g++', '-std=c++14', '-Wall', '-Wextra', '-Werror',
                    '-fsanitize=undefined', '-fno-sanitize-recover=all',
                    '-I', str(ROOT), str(cpp), '-o', str(executable)], check=True)
    subprocess.run([str(executable)], check=True)
