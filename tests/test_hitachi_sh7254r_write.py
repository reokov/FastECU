#!/usr/bin/env python3
"""Compile selected production programming methods with a synthetic transport.

No native GUI, real adapter, ECU, firmware encryption or real key calculation.
"""
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT / 'modules/ecu/flash_ecu_subaru_hitachi_sh72543r_can.cpp').read_text()
def extract(first, last):
    start = source.index(first)
    return source[start:source.index(last, start)]
methods = extract('void FlashEcuSubaruHitachiSH72543rCan::closeEvent(', '\n\n') + '\n'
methods += extract('bool FlashEcuSubaruHitachiSH72543rCan::send_checked_frame(', 'bool FlashEcuSubaruHitachiSH72543rCan::read_exchange(')
methods += extract('int FlashEcuSubaruHitachiSH72543rCan::reflash_block(', '/*\n * Generate tcu hitachi')
methods += source[source.index('void FlashEcuSubaruHitachiSH72543rCan::delay('):]
STUB = r'''
#pragma once
#include <cassert>
#include <cstdint>
#include <string>
#include <vector>
using std::uint8_t; using std::uint16_t; using std::uint32_t; using std::uint64_t;
struct QByteArray {
    std::string b;
    static QByteArray fromHex(const char *s) {
        QByteArray a; std::string v(s); assert(v.size()%2==0);
        for (size_t i=0;i<v.size();i+=2) a.b.push_back(char(std::stoi(v.substr(i,2),nullptr,16)));
        return a;
    }
    int size() const { return int(b.size()); }
    int length() const { return size(); }
    bool isEmpty() const { return b.empty(); }
    char at(int i) const { return b.at(i); }
    char &operator[](int i) { return b.at(i); }
    QByteArray mid(int from,int count=-1) const { return {b.substr(from,count<0?std::string::npos:size_t(count))}; }
    void append(const QByteArray &o) { b+=o.b; }
    void append(char c) { b.push_back(c); }
    void clear() { b.clear(); }
};
struct QString {
    std::string b;
    QString()=default;
    QString(const char *s):b(s){}
    QString(std::string s):b(s){}
    template<class... T> QString arg(T...) const { return *this; }
    static QString number(int n) { return QString(std::to_string(n)); }
    QString toUpper() const { return *this; }
    QString trimmed() const { return *this; }
    QByteArray toUtf8() const { return {b}; }
    bool isEmpty() const { return b.empty(); }
    QString &operator+=(const QString &o) {b+=o.b;return *this;}
    friend QString operator+(const QString &a,const QString &o) {return QString(a.b+o.b);}
};
inline char QLatin1Char(char c) {return c;}
static int64_t clockMs=0;
struct QEventLoop { enum { AllEvents=0 }; };
struct QCoreApplication { static void processEvents(int,int) { ++clockMs; } };
struct QElapsedTimer {
    int64_t since=-1;
    void start() {since=clockMs;}
    int64_t elapsed() const {assert(since>=0);return clockMs-since;}
};
'''
DRIVER = r'''
#include "qt_stubs.h"
#include "modules/ecu/hitachi_sh7254r_reply.h"
#include "modules/page_write_retry.h"
#include <iostream>
#define emit
#define STATUS_SUCCESS 0
#define STATUS_ERROR 1
struct flashblock {uint32_t start,len;};
struct flashdev_t {uint32_t romsize,numblocks;const flashblock *fblocks;};
static const flashblock blocks2[]={{0,0x6000},{0x6000,0x1FA000}};
static const flashblock blocks25[]={{0,0x6000},{0x6000,0x27A000}};
static const flashblock blocks15[]={{0,0x8000},{0x8000,0x178000}};
static const flashdev_t flashdevices[]={{0x200000,2,blocks2},{0x280000,2,blocks25},{0x180000,2,blocks15}};
static QByteArray reply(const char *hex){return QByteArray::fromHex(hex);}
struct QCloseEvent {bool ignored=false;void ignore(){ignored=true;}};
struct FakeSerial {
    enum Fault { None, SessionDenied, ShortSeed, KeyDenied, JumpDenied, LargerAccepted,
        LargerPendingAccepted, WindowInvalid, WindowDenied, ErasePending, EraseWrongRoutine,
        EraseTimeout, EraseSendFailed, PageSendFailed, PageForeign, PageTimeout,
        PagePending, CloseDenied, VerifyWrongRoutine, VerifyPending, VerifyTimeout } fault=None;
    bool direct=true,open=true;
    int model=0,perRequest=0;
    std::vector<QByteArray> sent;
    std::vector<int64_t> sendTimes, pageAckTimes;
    bool is_serial_port_open(){return open;}
    bool isDirectConnection(){return direct;}
    bool write_serial_frame_checked(const QByteArray &frame){
        sent.push_back(frame);sendTimes.push_back(clockMs);perRequest=0;
        auto service=uint8_t(frame.at(4));
        return !((fault==EraseSendFailed&&service==0x31)||(fault==PageSendFailed&&service==0xB6));
    }
    QByteArray write_serial_data_echo_check(const QByteArray &frame){write_serial_frame_checked(frame);return {};}
    int count(uint8_t service)const{int n=0;for(auto &f:sent)if(uint8_t(f.at(4))==service)++n;return n;}
    QByteArray read_serial_data(uint16_t ms){
        assert(!sent.empty());++perRequest;clockMs+=10;
        const auto &f=sent.back();auto sid=uint8_t(f.at(4));
        if(sid==0x10){
            if(uint8_t(f.at(5))==0x43)return fault==SessionDenied?reply("000007E87F1022"):reply("000007E85043");
            return fault==JumpDenied?reply("000007E87F1022"):reply("000007E85042");
        }
        if(sid==0x27){
            if(uint8_t(f.at(5))==1)return fault==ShortSeed?reply("000007E86701AB"):reply("000007E8670101020304");
            return fault==KeyDenied?reply("000007E87F2735"):reply("000007E86702");
        }
        if(sid==0x34){
            assert(f.size()==13);
            uint32_t len=(uint32_t(uint8_t(f.at(10)))<<16)|(uint32_t(uint8_t(f.at(11)))<<8)|uint8_t(f.at(12));
            if(model==2){
                assert(len==0x178000 && uint8_t(f.at(7))==0 && uint8_t(f.at(8))==0x80 && uint8_t(f.at(9))==0);
            }
            if(model==0&&len==0x27A000){
                if(fault==WindowInvalid)return reply("000007E87F34");
                if(fault==LargerPendingAccepted&&perRequest==1)return reply("000007E87F3478");
                if(fault==LargerAccepted||fault==LargerPendingAccepted)return reply("000007E874200104");
                return reply("000007E87F3431");
            }
            return fault==WindowDenied?reply("000007E87F3422"):reply("000007E874200104");
        }
        if(sid==0xB6){
            assert(f.size()==264);
            if(fault==PageForeign){clockMs+=ms;return reply("000007E9F6");}
            if(fault==PageTimeout){clockMs+=ms;return {};}
            if(fault==PagePending&&perRequest==1)return reply("000007E87FB678");
            pageAckTimes.push_back(clockMs);
            return reply("000007E8F6");
        }
        if(sid==0x37)return fault==CloseDenied?reply("000007E87F3722"):reply("000007E877");
        assert(sid==0x31);
        if(uint8_t(f.at(7))==1){
            if(fault==EraseTimeout){clockMs+=ms;return {};}
            if(fault==ErasePending&&perRequest==1)return reply("000007E87F3178");
            return fault==EraseWrongRoutine?reply("000007E871010202"):reply("000007E871010201");
        }
        assert(uint8_t(f.at(7))==2);
        if(fault==VerifyTimeout){clockMs+=ms;return {};}
        if(fault==VerifyPending&&perRequest==1)return reply("000007E87F3178");
        return fault==VerifyWrongRoutine?reply("000007E871010201"):reply("000007E871010202");
    }
};
struct QDialog { static void closeEvent(QCloseEvent*){} };
struct FlashEcuSubaruHitachiSH72543rCan {
    FakeSerial port;FakeSerial *serial=&port;
    bool kill_process=false,kernel_alive=false,write_in_progress=false,sh7059_identity_confirmed=false;
    bool operation_active=false;
    std::string cmd_type="write";
    int mcu_type_index=0,serial_read_timeout=2000,warnings=0;
    uint32_t flashbytescount=0x200,flashbytesindex=0;
    FlashEcuSubaruHitachiSH72543rCan(){clockMs=0;}
    template<class T> void LOG_E(T,bool,bool){}
    template<class T> void LOG_I(T,bool,bool){}
    template<class T> void LOG_W(T,bool,bool){++warnings;}
    void delay(int ms);
    int progress=0;
    void set_progressbar_value(int value){progress=value;}
    QByteArray generate_can_seed_key(const QByteArray &seed){assert(seed.size()==4);return reply("01020304");}
    bool send_checked_frame(const QByteArray &,bool=false);
    void closeEvent(QCloseEvent *);
    QByteArray request_download_message(uint32_t=0);
    HitachiSh7254rReply::Result programming_exchange(const QByteArray &,QByteArray &,uint8_t,std::initializer_list<uint8_t>,int=0,int=0);
    int erase_mem();
    int reflash_block(const uint8_t *,const flashdev_t *,unsigned);
};
'''
CASES = r'''
int main(){
    int n=0;
    for(int model=0;model<2;++model){
        FlashEcuSubaruHitachiSH72543rCan d;d.mcu_type_index=model;d.port.model=model;
        assert(d.erase_mem()==STATUS_SUCCESS && d.port.count(0x31)==1);++n;
    }
    for(auto fault:{FakeSerial::SessionDenied,FakeSerial::ShortSeed,FakeSerial::KeyDenied,
                   FakeSerial::JumpDenied,FakeSerial::LargerAccepted,FakeSerial::LargerPendingAccepted,
                   FakeSerial::WindowInvalid,FakeSerial::WindowDenied}){
        FlashEcuSubaruHitachiSH72543rCan d;d.port.fault=fault;
        assert(d.erase_mem()==STATUS_ERROR && d.port.count(0x31)==0);++n;
    }
    {
        FlashEcuSubaruHitachiSH72543rCan d;d.kernel_alive=true;
        assert(d.erase_mem()==STATUS_SUCCESS && d.port.count(0x27)==0 && d.port.count(0x31)==1);++n;
    }
    for(auto fault:{FakeSerial::ErasePending,FakeSerial::EraseWrongRoutine,FakeSerial::EraseTimeout,FakeSerial::EraseSendFailed}){
        FlashEcuSubaruHitachiSH72543rCan d;d.port.fault=fault;
        assert(d.erase_mem()==(fault==FakeSerial::ErasePending?STATUS_SUCCESS:STATUS_ERROR));
        assert(d.port.count(0x31)==1);++n;
    }
    {
        FlashEcuSubaruHitachiSH72543rCan d;QCloseEvent event;d.write_in_progress=true;
        d.closeEvent(&event);assert(event.ignored&&!d.kill_process);++n;
        d.write_in_progress=false;QCloseEvent read;d.closeEvent(&read);assert(!read.ignored&&d.kill_process);++n;
    }
    static const flashblock tiny[]={{0,0x6000},{0x6000,0x200}};
    static const flashdev_t model={0x6200,2,tiny};
    std::vector<uint8_t> data(0x6200,0xA5);
    for(auto fault:{FakeSerial::None,FakeSerial::PagePending,FakeSerial::PageSendFailed,FakeSerial::PageForeign,
                   FakeSerial::PageTimeout,FakeSerial::CloseDenied,FakeSerial::VerifyWrongRoutine,
                   FakeSerial::VerifyPending,FakeSerial::VerifyTimeout}){
        FlashEcuSubaruHitachiSH72543rCan d;d.port.fault=fault;
        const bool ok=fault==FakeSerial::None||fault==FakeSerial::PagePending||fault==FakeSerial::VerifyPending;
        assert(d.reflash_block(data.data(),&model,1)==(ok?STATUS_SUCCESS:STATUS_ERROR));
        // 100% is reserved for a confirmed ECU checksum, not just page transfer.
        assert((d.progress==100)==ok);
        if(fault==FakeSerial::PageSendFailed)assert(d.port.count(0xB6)==1&&d.port.count(0x37)==0);
        if(fault==FakeSerial::PageForeign||fault==FakeSerial::PageTimeout)assert(d.port.count(0xB6)==3&&d.port.count(0x37)==0);
        if(fault==FakeSerial::CloseDenied)assert(d.port.count(0x37)==1&&d.port.count(0x31)==0);
        if(ok||fault==FakeSerial::VerifyWrongRoutine||fault==FakeSerial::VerifyTimeout)assert(d.port.count(0xB6)==2&&d.port.count(0x37)==1&&d.port.count(0x31)==1);
        ++n;
    }
    {
        FlashEcuSubaruHitachiSH72543rCan d;
        assert(d.reflash_block(data.data(),&model,2)==STATUS_ERROR && d.port.sent.empty());++n;
    }
    // The production loop must settle after the final ACK, never after
    // Response Pending, and must not inject new diagnostic services.
    for(auto fault:{FakeSerial::None,FakeSerial::PagePending}){
        FlashEcuSubaruHitachiSH72543rCan d;d.port.fault=fault;
        assert(d.reflash_block(data.data(),&model,1)==STATUS_SUCCESS);
        assert(d.port.sent.size()==4 && d.port.pageAckTimes.size()==2);
        assert(d.port.sendTimes[1]-d.port.pageAckTimes[0]>=7);
        assert(d.port.sendTimes[2]-d.port.pageAckTimes[1]>=7);
        assert(d.port.count(0x3E)==0 && d.port.count(0x28)==0 && d.port.count(0x85)==0);
        ++n;
    }
    {
        FlashEcuSubaruHitachiSH72543rCan d;d.delay(0);assert(clockMs==0);
        d.delay(7);assert(clockMs==7);++n;
    }
    // Inject a hypothetical same-source, unsolicited TesterPresent reply.
    // The old retry policy will drain the real ACK and resend the same page.
    // This demonstrates why concurrent keep-alive must not be added blindly.
    for(auto unexpected:{reply("000007E87E00"),reply("000007E87F3E12")}){
        PageWriteRetry::Options o;
        o.ignore=[](const QByteArray &frame){
            return HitachiSh7254rReply::classify(frame,0xB6,{0xF6})==HitachiSh7254rReply::Result::Foreign;
        };
        int sends=0;size_t index=0;clockMs=0;
        std::vector<QByteArray> frames={unexpected,reply("000007E8F6"),QByteArray(),reply("000007E8F6")};
        auto result=PageWriteRetry::write_page([&]{++sends;},[&](int ms){
            clockMs+=ms;assert(index<frames.size());return frames[index++];
        },o,nullptr);
        assert(result.isEmpty()&&sends==2&&index==frames.size());++n;
    }
    {
        FlashEcuSubaruHitachiSH72543rCan d;d.mcu_type_index=2;d.port.model=2;
        assert(d.erase_mem()==STATUS_ERROR&&d.port.sent.empty());
        d.sh7059_identity_confirmed=true;d.kernel_alive=true;
        assert(d.erase_mem()==STATUS_ERROR&&d.port.sent.empty());++n;
    }
    for(auto fault:{FakeSerial::None,FakeSerial::SessionDenied,FakeSerial::ShortSeed,FakeSerial::KeyDenied,FakeSerial::JumpDenied,FakeSerial::WindowDenied}){
        FlashEcuSubaruHitachiSH72543rCan d;d.mcu_type_index=2;d.port.model=2;d.sh7059_identity_confirmed=true;d.port.fault=fault;
        assert(d.erase_mem()==(fault==FakeSerial::None?STATUS_SUCCESS:STATUS_ERROR));
        assert(d.port.count(0x31)==(fault==FakeSerial::None?1:0));++n;
    }
    {
        FlashEcuSubaruHitachiSH72543rCan d;d.mcu_type_index=2;d.port.model=2;
        const auto &m=flashdevices[2];std::vector<uint8_t> data(m.romsize,0xA5);
        d.flashbytescount=m.fblocks[1].len;
        assert(d.reflash_block(data.data(),&m,1)==STATUS_SUCCESS);
        assert(d.port.count(0xB6)==6016&&d.port.count(0x37)==1&&d.port.count(0x31)==1&&d.progress==100);
        for(int i=0;i<6016;++i){const auto &f=d.port.sent[i];
            uint32_t address=(uint32_t(uint8_t(f.at(5)))<<16)|(uint32_t(uint8_t(f.at(6)))<<8)|uint8_t(f.at(7));
            assert(address==0x8000+uint32_t(i)*256 && uint8_t(f.at(4))==0xB6);
            if(i)assert(d.port.sendTimes[i]-d.port.pageAckTimes[i-1]>=7);
        }++n;
    }
    for(auto fault:{FakeSerial::PageTimeout,FakeSerial::PageForeign,FakeSerial::PageSendFailed}){
        FlashEcuSubaruHitachiSH72543rCan d;d.mcu_type_index=2;d.port.model=2;d.port.fault=fault;
        const auto &m=flashdevices[2];std::vector<uint8_t> data(m.romsize,0xA5);
        assert(d.reflash_block(data.data(),&m,1)==STATUS_ERROR);
        assert(d.port.count(0xB6)==1&&d.port.count(0x37)==0&&d.progress!=100);++n;
    }
    // Existing callers without a sendFailed hook retain their retry behavior.
    {
        PageWriteRetry::Options o;int sends=0;clockMs=0;
        auto result=PageWriteRetry::write_page([&]{++sends;},[&](int ms){clockMs+=ms;return sends==1?QByteArray():reply("000007E8F6");},o,nullptr);
        assert(result.isEmpty()&&sends==2);++n;
    }
    std::cout<<"PASS "<<n<<" Hitachi production programming and close-guard scenarios\n";
}
'''
with tempfile.TemporaryDirectory() as directory:
    directory=Path(directory)
    (directory/'qt_stubs.h').write_text(STUB)
    for name in ('QByteArray','QElapsedTimer','QString'):
        (directory/name).write_text('#include "qt_stubs.h"\n')
    cpp=directory/'test.cpp'; executable=directory/'test'
    cpp.write_text(DRIVER+methods+CASES,encoding='utf-8')
    subprocess.run(['g++','-std=c++14','-Wall','-Wextra','-Werror','-fsanitize=undefined,float-cast-overflow',
                    '-fno-sanitize-recover=all','-I',str(directory),'-I',str(ROOT),str(cpp),'-o',str(executable)],check=True)
    subprocess.run([str(executable)],check=True)
