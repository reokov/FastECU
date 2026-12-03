#!/usr/bin/env python3
"""Exercise the actual Hitachi acquisition block and checked send with doubles.

The checked-open double models the real device/channel flags; the existing
terminal acquisition suite covers the complete checked-open implementation.
No adapter, native Qt or ECU operation is used.
"""
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
driver = (ROOT / 'modules/ecu/flash_ecu_subaru_hitachi_sh72543r_can.cpp').read_text()
transport = (ROOT / 'serial_port/serial_port_actions_direct.cpp').read_text()
start = driver.index('    // Checked sends require the device/channel state')
opening = driver[start:driver.index('\n}', start)]
start = transport.index('bool SerialPortActionsDirect::write_serial_frame_checked(')
send = transport[start:transport.index('\n}', start) + 2] + '\n'

STUB = r'''
#include <cassert>
#include <iostream>
#include <string>
#define _WIN32
#define emit
struct QString : std::string {
    using std::string::string;
    QString()=default;
    QString(const std::string &s):std::string(s){}
    bool isEmpty()const{return empty();}
};
constexpr unsigned ISO15765_FRAME_PAD=0x40;
constexpr unsigned STATUS_NOERROR=0;
constexpr int PASSTHRU_MSG_DATA_SIZE=4128;
struct QByteArray : std::string {
    using std::string::string;
    bool isEmpty() const { return empty(); }
    int size() const { return static_cast<int>(std::string::size()); }
};
struct PASSTHRU_MSG {
    unsigned long ProtocolID=0,TxFlags=0,DataSize=0;
    unsigned char Data[PASSTHRU_MSG_DATA_SIZE]={};
};
struct J2534 {
    int calls=0;
    unsigned long status=0,count=1;
    long PassThruWriteMsgs(unsigned long channel,PASSTHRU_MSG *msg,unsigned long *n,unsigned long timeout){
        assert(channel==73 && msg->ProtocolID==6 && msg->TxFlags==ISO15765_FRAME_PAD);
        assert(msg->DataSize==6 && msg->Data[2]==7 && msg->Data[3]==0xe0);
        assert(msg->Data[4]==9 && msg->Data[5]==4 && *n==1 && timeout==100);
        ++calls; *n=count; return status;
    }
};
struct PlainSerial { int write(const QByteArray &b){return b.size();} };
struct QSignalBlocker { explicit QSignalBlocker(PlainSerial*){} };
struct SerialPortActionsDirect {
    bool opened=false,use_openport2_adapter=true,J2534_open_ok=false,J2534_connect_ok=false;
    bool is_can_connection=false,is_iso15765_connection=true;
    unsigned long protocol=6,chanID=73;
    J2534 adapter; J2534 *j2534=&adapter;
    PlainSerial port; PlainSerial *serial=&port;
    bool is_serial_port_open(){return opened;}
    unsigned long can_id_flag(){return 0;}
    void write_serial_data_echo_check(const QByteArray&){assert(false);}
    bool write_serial_frame_checked(const QByteArray&);
};
struct SerialPortActions : SerialPortActionsDirect {
    bool direct=true,allowOpen=true,emptyName=false,remoteClosed=false;
    int checkedOpens=0,legacyOpens=0;
    bool isDirectConnection(){return direct;}
    bool open_serial_port_checked(QString &error){
        ++checkedOpens;
        if (!allowOpen){error="Filter configuration failed";return false;}
        opened=J2534_open_ok=J2534_connect_ok=true;
        return true;
    }
    QString open_serial_port(){
        ++legacyOpens;
        opened=!remoteClosed;
        // Legacy successful acquisition does not set the two checked flags.
        return emptyName?QString(""):QString("OpenPort");
    }
};
struct Hitachi;
struct QMessageBox {static void warning(Hitachi*,const QString&,const QString&);};
struct Hitachi {
    SerialPortActions facade; SerialPortActions *serial=&facade;
    QString error,warning;
    int finished=0,closes=0,prompts=0;
    QString tr(const char *s){return s;}
    void LOG_E(const QString &s,bool,bool){error=s;}
    void external_logger(const QString &s){assert(s=="Finished");++finished;}
    void close(){++closes;}
    bool open();
};
void QMessageBox::warning(Hitachi *h,const QString&,const QString &s){h->warning=s;}
'''
CASES = r'''
int main(){
    const QByteArray frame("\0\0\x07\xe0\x09\x04",6);
    int n=0;
    {SerialPortActions s; assert(!s.open_serial_port().isEmpty());
     assert(s.is_serial_port_open() && !s.J2534_open_ok && !s.J2534_connect_ok);
     assert(!s.write_serial_frame_checked(frame) && s.adapter.calls==0); ++n;}
    {Hitachi h;assert(h.open());auto &s=h.facade;
     assert(s.checkedOpens==1 && s.legacyOpens==0 && h.prompts==0 && h.finished==0);
     assert(s.write_serial_frame_checked(frame) && s.adapter.calls==1); ++n;}
    {Hitachi h;h.facade.allowOpen=false;assert(!h.open());
     assert(h.facade.checkedOpens==1 && h.facade.legacyOpens==0 && h.prompts==0);
     assert(h.finished==0 && h.closes==0 && h.facade.adapter.calls==0);
     assert(h.error=="Cannot open Hitachi transport: Filter configuration failed" && h.warning==h.error); ++n;}
    {Hitachi h;h.facade.direct=false;assert(h.open());
     assert(h.facade.checkedOpens==0 && h.facade.legacyOpens==1 && h.prompts==0 && h.finished==0); ++n;}
    for(int mode=0;mode<2;++mode){Hitachi h;h.facade.direct=false;
     h.facade.emptyName=mode==0;h.facade.remoteClosed=mode==1;assert(!h.open());
     assert(h.facade.checkedOpens==0 && h.facade.legacyOpens==1 && h.prompts==0);
     assert(h.finished==0 && h.closes==0 && h.error=="Cannot open Hitachi transport: Remote interface did not open."); ++n;}
    for(int mode=0;mode<2;++mode){Hitachi h;assert(h.open());
     if(mode==0) h.facade.adapter.status=7;else h.facade.adapter.count=0;
     assert(!h.facade.write_serial_frame_checked(frame) && h.facade.adapter.calls==1); ++n;}
    std::cout << "PASS " << n << " Hitachi transport opening/send scenarios\n";
}
'''
with tempfile.TemporaryDirectory() as d:
    cpp=Path(d)/'transport.cpp'; exe=Path(d)/'transport'
    cpp.write_text(STUB+'\n'+send+'\nbool Hitachi::open(){\n'+opening+'\n}\n'+CASES)
    subprocess.run(['g++','-std=c++11','-Wall','-Wextra','-Werror','-fsanitize=undefined',
                    '-fno-sanitize-recover=all',str(cpp),'-o',str(exe)],check=True)
    subprocess.run([str(exe)],check=True)
