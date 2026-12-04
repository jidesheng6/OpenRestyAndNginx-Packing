from pathlib import Path
import re
import struct
import sys
import os

profile=os.environ.get('TARGET_PROFILE','uos-glibc234')
settings={'uos-glibc234':('/lib/ld-linux-sw-64.so.2',(2,34)),
          'kylin-glibc228':('/lib/ld-linux.so.2',(2,28))}
loader,max_glibc=settings[profile]

for name in sys.argv[1:]:
    path=Path(name)
    data=path.read_bytes()
    assert data[:6]==b'\x7fELF\x02\x01', 'Not ELF64 little-endian: '+name
    assert struct.unpack_from('<H',data,18)[0]==0x9916, 'Not SW64: '+name
    phoff=struct.unpack_from('<Q',data,32)[0]
    phsize,phnum=struct.unpack_from('<HH',data,54)
    loaders=[]
    for i in range(phnum):
        kind,flags,off,va,pa,size,ms,align=struct.unpack_from('<IIQQQQQQ',data,phoff+i*phsize)
        if kind==3:loaders.append(data[off:off+size].rstrip(b'\0'))
    if path.name in ('sw64-toolchain-smoke','nginx'): assert loaders==[loader.encode()],loaders
    versions=[tuple(map(int,v.split(b'.'))) for v in re.findall(rb'GLIBC_([0-9]+\.[0-9]+(?:\.[0-9]+)?)',data)]
    assert all(v<=max_glibc for v in versions), ('Requires newer glibc',versions)
    print('ELF PASS:',path.name,'SW64, loader',loaders,'highest glibc',max(versions,default=()))
