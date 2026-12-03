#!/usr/bin/env python3
"""Exercise production Hitachi action lifecycle and read-only identity queries.

Widget, transport and operation doubles; no native Qt, ECU or vendor DLL.
"""
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT / 'modules/ecu/flash_ecu_subaru_hitachi_sh72543r_can.cpp').read_text()

def method(signature):
    start = source.index(signature)
    return source[start:source.index('\n}', start) + 2] + '\n'

methods = ''.join(method('void FlashEcuSubaruHitachiSH72543rCan::' + name + '(')
                  for name in ('close_connection', 'set_operation_busy', 'run_action',
                               'read_identifiers', 'closeEvent', 'reject'))
STUB = r'''
#include "modules/ecu/hitachi_sh7254r_reply.h"
#include <cassert>
#include <cctype>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>
#define emit
struct QByteArray : std::string {
    using std::string::string;
    QByteArray()=default;
    QByteArray(const std::string &v):std::string(v){}
    bool isEmpty()const{return empty();}
    int size()const{return int(std::string::size());}
    QByteArray mid(int from,int count)const{return from>=size()?QByteArray():QByteArray(substr(from,count));}
    static QByteArray fromHex(const char *v){QByteArray out;while(*v){out+=char(std::stoi(std::string(v,2),nullptr,16));v+=2;}return out;}
    QByteArray toHex()const{QByteArray out;const char *h="0123456789abcdef";for(unsigned char c:*this){out+=h[c>>4];out+=h[c&15];}return out;}
    QByteArray toUpper()const{QByteArray out=*this;for(char &c:out)c=char(std::toupper(static_cast<unsigned char>(c)));return out;}
};
struct QString : std::string {
    using std::string::string;
    QString()=default;
    QString(const std::string &v):std::string(v){}
    static QString fromLatin1(const QByteArray &v){return QString(v);}
    bool isEmpty()const{return empty();}
    QString trimmed()const{const auto first=find_first_not_of(' ');return first==npos?QString():QString(substr(first,find_last_not_of(' ')-first+1));}
    QString arg(int n)const{auto out=*this;out.replace(out.find("%1"),2,std::to_string(n));return out;}
    QString arg(double n,int,char,int)const{return arg(int(n));}
};
static int64_t clockMs=0;
struct QElapsedTimer {int64_t startMs=0;void start(){startMs=clockMs;}int64_t elapsed(){return clockMs-startMs;}};
struct Button {
    bool enabled=true,visible=true;QString label;
    void setEnabled(bool v){enabled=v;}void setVisible(bool v){visible=v;}void setText(const QString &v){label=v;}
};
struct QCloseEvent {bool ignored=false;void ignore(){ignored=true;}};
struct QDialog {int closed=0;void closeEvent(QCloseEvent*){++closed;}void reject(){++closed;}};
struct FlashEcuSubaruHitachiSH72543rCan;
struct QMessageBox {
    enum {Ok=1,Cancel=2};
    static int warning(FlashEcuSubaruHitachiSH72543rCan*,const QString&,const QString&,int,int);
};
struct FakeSerial {
    bool direct=true,opened=false,releaseOk=true;
    int releases=0,reads=0,requestIndex=-1,perRequest=0;
    int noReply=-1,pendingAt=-1,sendFail=-1,negativeAt=-1;
    bool blankVin=false,badDesc=false;
    std::vector<QByteArray> requests;
    bool isDirectConnection(){return direct;}
    bool get_use_openport2_adapter(){return true;}
    bool get_is_comm_busy(){return false;}
    unsigned long read_vbatt(){assert(opened&&requests.empty());return 13000;}
    bool is_serial_port_open(){return opened;}
    bool release_serial_port_checked(){++releases;if(releaseOk)opened=false;return releaseOk;}
    bool reset_connection(){return release_serial_port_checked();}
    bool send(const QByteArray &f){
        assert(opened);++requestIndex;perRequest=0;requests.push_back(f);
        return requestIndex!=sendFail;
    }
    QByteArray read_serial_data(uint16_t ms){
        assert(opened);++reads;++perRequest;
        if(requestIndex==noReply){clockMs+=ms;return {};}
        if(requestIndex==pendingAt){
            if(perRequest==1){QByteArray f=QByteArray::fromHex("000007E87F");f+=requests.back().at(4);f+=char(0x78);return f;}
            clockMs+=ms;return {};
        }
        if(requestIndex==negativeAt){QByteArray f=QByteArray::fromHex("000007E87F");f+=requests.back().at(4);f+=char(0x11);return f;}
        const auto &f=requests.back();
        if(f==QByteArray::fromHex("000007E0AA"))return QByteArray::fromHex("000007E8EA0000000102030405");
        if(f==QByteArray::fromHex("000007E00902"))return QByteArray::fromHex("000007E8490201")+std::string(17,blankVin?char(0xff):'A');
        if(f==QByteArray::fromHex("000007E00904"))return QByteArray::fromHex("000007E8490401")+std::string("TEST1234")+std::string(8,'\0');
        if(f==QByteArray::fromHex("000007E022F197"))return QByteArray::fromHex("000007E862F197")+std::string(32,badDesc?char(0xff):'B');
        if(f==QByteArray::fromHex("000007E00906"))return QByteArray::fromHex("000007E849060112345678");
        assert(false);return {};
    }
};
struct FlashEcuSubaruHitachiSH72543rCan : QDialog {
    FakeSerial port;FakeSerial *serial=&port;
    struct Cal {QByteArray FullRomData;QString RomId="original";} cal;
    Cal *ecuCalDef=&cal;
    Button read,ident,close,stop,battery;
    struct Ui {Button *stopButton,*vBattLabel;} uiObj{&stop,&battery}; Ui *ui=&uiObj;
    Button *read_button=&read,*ident_button=&ident,*close_button=&close;
    QString cmd_type="read";
    bool operation_active=false,transport_unusable=false,kill_process=false,kernel_alive=false;
    bool sh7059_identity_confirmed=false,read_cleanup_ok=true,write_in_progress=false;
    QByteArray sh7059_cal_id;
    bool openOk=true,operationOk=true,stopDuringOperation=false,reenter=false;
    int opens=0,operations=0,finished=0,progress=0,read_timeout_ms=2000,read_pending_ms=10000;
    int answer=QMessageBox::Ok;
    std::vector<QString> log;
    QString tr(const char *s){return s;}
    void LOG_I(const QString &s,bool,bool){log.push_back(s);}
    void LOG_W(const QString &s,bool,bool){log.push_back(s);}
    void LOG_E(const QString &s,bool,bool){log.push_back(s);}
    void external_logger(const QString &s){assert(s=="Finished"&&operation_active);++finished;}
    void set_progressbar_value(int value){progress=value;}
    bool open_connection(){++opens;assert(operation_active&&!close.enabled);return port.opened=openOk;}
    bool send_checked_frame(const QByteArray &f){return port.send(f);}
    void execute_operation(int ret){
        assert(operation_active&&port.opened&&!read.enabled&&!ident.enabled&&!close.enabled);
        if(ret!=QMessageBox::Ok)return;
        ++operations;
        if(reenter)run_action(true);
        if(stopDuringOperation){QCloseEvent event;closeEvent(&event);assert(event.ignored);}
        if(operationOk&&!kill_process&&cmd_type=="read")cal.FullRomData="complete";
    }
    bool has(const char *s)const{for(const auto &v:log)if(v.find(s)!=std::string::npos)return true;return false;}
    void close_connection();void set_operation_busy(bool);void run_action(bool);
    void read_identifiers();void closeEvent(QCloseEvent*);void reject();
};
int QMessageBox::warning(FlashEcuSubaruHitachiSH72543rCan *d,const QString&,const QString&,int,int){return d->answer;}
'''
CASES = r'''
int main(){
    int n=0;
    auto ready=[](const FlashEcuSubaruHitachiSH72543rCan &d){assert(!d.operation_active&&!d.kill_process&&d.close.enabled&&!d.stop.visible&&d.closed==0);};
    {FlashEcuSubaruHitachiSH72543rCan d;d.run_action(true);ready(d);
     assert(d.port.requests.size()==5&&d.port.requests[0]==QByteArray::fromHex("000007E0AA")&&d.port.requests[4]==QByteArray::fromHex("000007E00906"));
     assert(d.has("Identification: 5/5")&&d.cal.RomId=="original"&&d.cal.FullRomData.empty());
     assert(d.opens==1&&d.port.releases==1&&d.finished==1&&d.operations==0&&d.read.enabled&&d.ident.enabled);++n;}
    for(int mode=0;mode<4;++mode){FlashEcuSubaruHitachiSH72543rCan d;
     d.port.blankVin=mode==0;d.port.badDesc=mode==1;d.port.noReply=mode==2?1:-1;d.port.negativeAt=mode==3?1:-1;
     d.run_action(true);ready(d);assert(d.port.requests.size()==5&&d.has("Identification: 4/5")&&d.port.releases==1);++n;}
    {FlashEcuSubaruHitachiSH72543rCan d;d.port.pendingAt=1;d.run_action(true);ready(d);
     assert(d.port.requests.size()==2&&d.has("unresolved Response Pending")&&d.port.releases==1);++n;}
    {FlashEcuSubaruHitachiSH72543rCan d;d.port.sendFail=1;d.run_action(true);ready(d);
     assert(d.port.requests.size()==2&&d.port.releases==1);++n;}
    {FlashEcuSubaruHitachiSH72543rCan d;d.run_action(false);ready(d);
     assert(d.operations==1&&d.finished==1&&d.port.releases==1&&!d.read.enabled&&d.ident.enabled);
     d.run_action(false);assert(d.opens==1&&d.operations==1);
     d.run_action(true);assert(d.opens==2&&d.port.releases==2&&d.cal.FullRomData=="complete"&&d.cal.RomId=="original");
     d.reject();assert(d.closed==1);++n;}
    {FlashEcuSubaruHitachiSH72543rCan d;d.operationOk=false;d.run_action(false);ready(d);
     assert(d.cal.FullRomData.empty()&&d.read.enabled&&d.port.releases==1&&d.finished==1);++n;}
    {FlashEcuSubaruHitachiSH72543rCan d;d.stopDuringOperation=true;d.run_action(false);ready(d);
     assert(d.cal.FullRomData.empty()&&d.read.enabled&&d.port.releases==1&&d.finished==1);++n;}
    {FlashEcuSubaruHitachiSH72543rCan d;d.openOk=false;d.run_action(false);ready(d);
     assert(d.operations==0&&d.port.releases==0&&d.finished==1&&d.read.enabled);++n;}
    {FlashEcuSubaruHitachiSH72543rCan d;d.port.releaseOk=false;d.run_action(false);ready(d);
     assert(d.transport_unusable&&!d.ident.enabled&&!d.read.enabled&&d.has("transport release failed"));d.run_action(true);assert(d.opens==1);++n;}
    {FlashEcuSubaruHitachiSH72543rCan d;d.reenter=true;d.run_action(false);ready(d);assert(d.opens==1&&d.port.requests.empty());++n;}
    for(int answer:{QMessageBox::Ok,QMessageBox::Cancel}){FlashEcuSubaruHitachiSH72543rCan d;d.cmd_type="write";d.answer=answer;d.stopDuringOperation=true;
     d.run_action(false);ready(d);assert(d.operations==int(answer==QMessageBox::Ok)&&d.port.releases==1&&d.finished==1);
     d.run_action(true);assert(d.opens==1);d.reject();assert(d.closed==1);++n;}
    {FlashEcuSubaruHitachiSH72543rCan d;d.set_operation_busy(true);d.reject();assert(d.kill_process&&d.closed==0);++n;}
    {FlashEcuSubaruHitachiSH72543rCan d;d.cmd_type="write";d.set_operation_busy(true);d.reject();assert(!d.kill_process&&d.closed==0);++n;}
    std::cout<<"PASS "<<n<<" Hitachi operation-window and identification scenarios\n";
}
'''
with tempfile.TemporaryDirectory() as d:
    cpp = Path(d) / 'window.cpp'
    exe = Path(d) / 'window'
    cpp.write_text(STUB + methods + CASES)
    subprocess.run(['g++', '-std=c++14', '-Wall', '-Wextra', '-Werror', '-fsanitize=undefined',
                    '-fno-sanitize-recover=all', '-I', str(ROOT), str(cpp), '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
