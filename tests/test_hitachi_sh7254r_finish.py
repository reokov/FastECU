#!/usr/bin/env python3
"""Exercise the production completion switch and write result propagation.

Uses synthetic dialog, memory and programming doubles, not native Qt or ECU.
"""
from pathlib import Path
import subprocess
import tempfile

ROOT=Path(__file__).resolve().parents[1]
source=(ROOT/'modules/ecu/flash_ecu_subaru_hitachi_sh72543r_can.cpp').read_text()
def extract(first,last):
    i=source.index(first)
    return source[i:source.index(last,i)]
switch=extract('    switch (ret)\n    {','\n}\n\nFlashEcuSubaruHitachiSH72543rCan::~')
close=extract('void FlashEcuSubaruHitachiSH72543rCan::closeEvent(','\n\n')
write=extract('int FlashEcuSubaruHitachiSH72543rCan::write_mem()','/*\n * Upload kernel')
STUB=r'''
#include "rom_checksum_profile.h"
#include <cassert>
#include <cstdint>
#include <iostream>
#include <memory>
#include <string>
#define emit
#define STATUS_SUCCESS 0
#define STATUS_ERROR 1
using QString=std::string;
// The production write_mem uses QString::number; keep the stub interface small.
struct Text : std::string {
    using std::string::string;
    Text()=default;
    Text(const std::string &v):std::string(v){}
    static Text number(unsigned n){return Text(std::to_string(n));}
};
#define QString Text
struct QByteArray {
    std::string bytes;
    int length() const {return int(bytes.size());}
    int size() const {return length();}
    const char *constData() const {return bytes.data();}
    char at(int i) const {return bytes.at(i);}
};
template<class T> using QScopedArrayPointer=std::unique_ptr<T[]>;
template<class T> struct QScopedValueRollback {
    T &ref, old;
    QScopedValueRollback(T &v,T next):ref(v),old(v){ref=next;}
    ~QScopedValueRollback(){ref=old;}
};
struct flashblock {uint32_t start,len;};
struct flashdev_t {const char *name;uint32_t romsize,numblocks;const flashblock *fblocks;};
static const flashblock blocks[]={{0,0x100},{0x100,0x100}};
static const flashblock blocks15[]={{0,0x8000},{0x8000,0x178000}};
static const flashdev_t flashdevices[]={{"synthetic",0x200,2,blocks},{"no writable block",0x100,1,blocks},{"SH7059_HITACHI",0x180000,2,blocks15}};
struct QCloseEvent {bool ignored=false;void ignore(){ignored=true;}};
struct FlashEcuSubaruHitachiSH72543rCan;
struct QMessageBox {
    enum {Ok=1, Cancel=2, Yes=4};
    static int information(FlashEcuSubaruHitachiSH72543rCan*,const QString&,const QString&,int=Ok,int=Ok);
    static int warning(FlashEcuSubaruHitachiSH72543rCan*,const QString&,const QString&);
    static int question(FlashEcuSubaruHitachiSH72543rCan*,const QString&,const QString&,int,int);
};
struct FlashEcuSubaruHitachiSH72543rCan {
    struct Cal {QByteArray FullRomData{std::string(0x200,'Z')};} cal;
    Cal *ecuCalDef=&cal;
    QString cmd_type="write";
    bool kill_process=false,kernel_alive=false,write_in_progress=false,read_cleanup_ok=true,sh7059_identity_confirmed=false;
    bool shortTransform=false;
    bool connectOk=true,eraseOk=true,checksumOk=true,readOk=true;
    int confirmation=QMessageBox::Ok,recovery=QMessageBox::Yes;
    int mcu_type_index=0,connections=0,erases=0,transfers=0,reads=0,ignition=0,infos=0,dialogs=0,finished=0,closes=0,errors=0;
    uint32_t flashbytescount=0,flashbytesindex=0;
    bool offConfirmed=false,offUnconfirmed=false;
    QString tr(const char *s){return QString(s);}
    void LOG_I(const QString &s,bool,bool){if(s.find("Operator confirmed ignition OFF.")==0)offConfirmed=true;}
    void LOG_W(const QString &s,bool,bool){if(s.find("Ignition OFF not confirmed.")==0)offUnconfirmed=true;}
    void LOG_E(const QString&,bool,bool){++errors;}
    void LOG_D(const QString&,bool,bool){}
    void external_logger(const QString &s){assert(s=="Finished");++finished;}
    void close(){QCloseEvent e;closeEvent(&e);assert(!e.ignored);++closes;}
    int connect_bootloader(){++connections;assert(write_in_progress==(cmd_type=="write"));return connectOk?0:1;}
    int read_mem(uint32_t,uint32_t){++reads;return readOk?0:1;}
    QByteArray encrypt_payload(QByteArray data,int){if(shortTransform)data.bytes.pop_back();return data;} // no real transform
    int erase_mem(){++erases;assert(write_in_progress);return eraseOk?0:1;}
    int reflash_block(const uint8_t*,const flashdev_t*,unsigned){++transfers;return checksumOk?0:1;}
    int write_mem();
    void closeEvent(QCloseEvent*);
    int finish(int ret);
};
int QMessageBox::information(FlashEcuSubaruHitachiSH72543rCan *d,const QString&,const QString &s,int buttons,int def){
    ++d->infos;
    if(s.find("Please turn the ignition OFF")!=std::string::npos){
        assert(d->checksumOk && d->transfers==1 && d->write_in_progress && d->finished==0);
        assert(buttons==(Ok|Cancel)&&def==Cancel);
        QCloseEvent event;d->closeEvent(&event);assert(event.ignored&&!d->kill_process);
        ++d->ignition;
        return d->confirmation;
    }
    return Ok;
}
int QMessageBox::warning(FlashEcuSubaruHitachiSH72543rCan *d,const QString&,const QString&){++d->dialogs;return Ok;}
int QMessageBox::question(FlashEcuSubaruHitachiSH72543rCan *d,const QString&,const QString&,int,int){return d->recovery;}
'''
CASES=r'''
int main(){
    int n=0;
    for(int button:{QMessageBox::Ok,QMessageBox::Cancel}){
        FlashEcuSubaruHitachiSH72543rCan d;d.confirmation=button;
        assert(d.finish(QMessageBox::Ok)==STATUS_SUCCESS);
        assert(d.erases==1&&d.transfers==1&&d.ignition==1&&d.finished==1&&d.closes==1&&d.errors==0);
        assert(!d.write_in_progress&&d.offConfirmed==(button==QMessageBox::Ok)&&d.offUnconfirmed==(button==QMessageBox::Cancel));++n;
    }
    for(int failure=0;failure<6;++failure){
        FlashEcuSubaruHitachiSH72543rCan d;
        if(failure==0)d.connectOk=false;
        if(failure==1)d.eraseOk=false;
        if(failure==2)d.checksumOk=false;
        if(failure==3){d.kernel_alive=true;d.recovery=QMessageBox::Cancel;}
        if(failure==4){d.mcu_type_index=1;d.cal.FullRomData.bytes.resize(0x100);}
        if(failure==5)d.cal.FullRomData.bytes.pop_back();
        assert(d.finish(QMessageBox::Ok)==STATUS_ERROR);
        assert(d.ignition==0&&d.finished==1&&d.dialogs==1&&d.closes==0&&d.errors>0&&!d.write_in_progress);
        assert(d.erases==(failure==1||failure==2?1:0));
        assert(d.transfers==(failure==2?1:0));++n;
    }
    {FlashEcuSubaruHitachiSH72543rCan d;d.kernel_alive=true;
     assert(d.finish(QMessageBox::Ok)==STATUS_SUCCESS&&d.ignition==1);++n;}
    {FlashEcuSubaruHitachiSH72543rCan d;
     assert(d.finish(QMessageBox::Cancel)==STATUS_ERROR&&d.connections==0&&d.erases==0&&d.ignition==0);++n;}
    for(bool cleanup:{true,false}){
        FlashEcuSubaruHitachiSH72543rCan d;d.cmd_type="read";d.read_cleanup_ok=cleanup;
        assert(d.finish(QMessageBox::Ok)==STATUS_SUCCESS&&d.reads==1&&d.ignition==0&&d.finished==1&&d.closes==1);
        assert(d.infos==int(cleanup)&&d.dialogs==int(!cleanup));++n;
    }
    {FlashEcuSubaruHitachiSH72543rCan d;d.cmd_type="read";d.readOk=false;
     assert(d.finish(QMessageBox::Ok)==STATUS_ERROR&&d.reads==1&&d.ignition==0&&d.dialogs==1);++n;}
    // A synthetic complete image with matching markers and a valid checksum.
    std::string image(0x180000,'\0');
    const auto put=[&](size_t p,uint16_t v){image[p]=char(v>>8);image[p+1]=char(v);};
    put(0x8000,0x5555);put(image.size()-14,0xAAAA);image.replace(0x19040,8,"LF6A200A");
    put(image.size()-2,uint16_t(0x5AA5-rom_checksum_profile::sumWords(image.data(),0x8000,image.size())));
    assert(rom_checksum_profile::supportedSh7059Image(image.data(),image.size()));
    for(int mode=0;mode<7;++mode){
        FlashEcuSubaruHitachiSH72543rCan d;d.mcu_type_index=2;d.cal.FullRomData.bytes=image;d.sh7059_identity_confirmed=true;
        if(mode==1)d.sh7059_identity_confirmed=false;
        if(mode==2)d.cal.FullRomData.bytes[0x8100]^=1;
        if(mode==3)d.cal.FullRomData.bytes[0x19040]='X';
        if(mode==4)d.cal.FullRomData.bytes.pop_back();
        if(mode==5)d.kernel_alive=true;
        if(mode==6)d.shortTransform=true;
        assert(d.finish(QMessageBox::Ok)==(mode==0?STATUS_SUCCESS:STATUS_ERROR));
        assert(d.erases==(mode==0?1:0)&&d.transfers==(mode==0?1:0)&&d.ignition==(mode==0?1:0));++n;
    }
    std::cout<<"PASS "<<n<<" Hitachi finish/result propagation scenarios\n";
}
'''
with tempfile.TemporaryDirectory() as directory:
    cpp=Path(directory)/'test.cpp';exe=Path(directory)/'test'
    cpp.write_text(STUB+close+'\n'+write+'\nint FlashEcuSubaruHitachiSH72543rCan::finish(int ret)\n{int result=STATUS_ERROR;\n'+switch+'\nreturn result;}\n'+CASES)
    subprocess.run(['g++','-std=c++14','-Wall','-Wextra','-Werror','-fsanitize=undefined',
                    '-fno-sanitize-recover=all','-I',str(ROOT),str(cpp),'-o',str(exe)],check=True)
    subprocess.run([str(exe)],check=True)
