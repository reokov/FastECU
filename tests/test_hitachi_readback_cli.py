#!/usr/bin/env python3
"""Exercise the offline verifier executable on synthetic complete ROMs."""
from pathlib import Path
import subprocess
import tempfile

ROOT=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as d:
    root=Path(d)
    exe=root/'verify'
    subprocess.run(['g++','-std=c++11','-Wall','-Wextra','-Werror','-fsanitize=undefined',
                    '-fno-sanitize-recover=all',str(ROOT/'tests/verify_hitachi_readback.cpp'),'-o',str(exe)],check=True)
    ref=root/'reference.bin'
    actual=root/'readback.bin'
    n=0
    for model,size,start in [('SH7059',0x180000,0x8000),('SH72543R',0x200000,0x6000),('SH72544R',0x280000,0x6000)]:
        image=bytearray(b'Z'*size)
        ref.write_bytes(image)
        for mode,code,word in [(0,0,'FULL_MATCH'),(1,3,'APPLICATION_MATCH_ONLY'),(2,1,'APPLICATION_MISMATCH'),(3,2,'INVALID'),(4,2,'INVALID')]:
            value=bytearray(image)
            if mode==1: value[start-1]=0
            if mode==2: value[-1]=0
            if mode==3: value.pop()
            if mode==4: value.append(0)
            actual.write_bytes(value)
            result=subprocess.run([str(exe),model,str(ref),str(actual)],capture_output=True,text=True)
            assert result.returncode==code and word in (result.stdout+result.stderr), result
            assert ref.read_bytes()==image and actual.read_bytes()==value
            n+=1
    assert subprocess.run([str(exe),'SH7059d',str(ref),str(actual)],capture_output=True).returncode==2
    n+=1
    assert subprocess.run([str(exe),'SH72544R',str(ref),str(root/'missing')],capture_output=True).returncode==2
    n+=1
    print(f'PASS {n} Hitachi offline verifier CLI scenarios')
