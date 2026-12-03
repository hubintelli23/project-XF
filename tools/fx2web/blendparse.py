import struct, re
class Blend:
    def __init__(s, path):
        d=s.d=open(path,'rb').read()
        assert d[:7]==b'BLENDER'
        s.hsize=int(d[7:9]); pos=s.hsize; s.blocks=[]
        while True:
            code=d[pos:pos+4]; sdna,=struct.unpack_from('<i',d,pos+4); old,ln,nr=struct.unpack_from('<Qqq',d,pos+8)
            pos+=32; s.blocks.append((code,sdna,old,ln,nr,pos)); pos+=ln
            if code==b'ENDB': break
        s.byold={b[2]:b for b in s.blocks}
        dna=[b for b in s.blocks if b[0]==b'DNA1'][0]; s.parse_dna(dna[5])
    def parse_dna(s,p):
        d=s.d; assert d[p:p+4]==b'SDNA'; p+=4
        def sec(tag):
            nonlocal p
            p=(p+3)&~3; assert d[p:p+4]==tag,(d[p:p+4],tag); p+=4
        sec(b'NAME'); n,=struct.unpack_from('<i',d,p); p+=4; s.names=[]
        for _ in range(n): e=d.index(b'\0',p); s.names.append(d[p:e].decode()); p=e+1
        sec(b'TYPE'); n,=struct.unpack_from('<i',d,p); p+=4; s.types=[]
        for _ in range(n): e=d.index(b'\0',p); s.types.append(d[p:e].decode()); p=e+1
        sec(b'TLEN'); s.tlen=list(struct.unpack_from('<%dH'%n,d,p)); p+=2*n
        sec(b'STRC'); m,=struct.unpack_from('<i',d,p); p+=4; s.structs=[]
        for _ in range(m):
            t,nf=struct.unpack_from('<hh',d,p); p+=4; f=[]
            for _ in range(nf): ft,fn=struct.unpack_from('<hh',d,p); p+=4; f.append((ft,fn))
            s.structs.append((t,f))
        s.sidx={s.types[t]:i for i,(t,_) in enumerate(s.structs)}
        # 필드 오프셋
        s.layout={}
        for i,(t,f) in enumerate(s.structs):
            off=0; L={}
            for ft,fn in f:
                name=s.names[fn]; size=s.fsize(ft,name); key=re.sub(r'[\*\[\]\(\)0-9]','',name) if False else re.match(r'[\*\(]*(\w+)',name).group(1)
                L[key]=(off,ft,name,size); off+=size
            s.layout[s.types[t]]=L
    def fsize(s,ft,name):
        arr=1
        for a in re.findall(r'\[(\d+)\]',name): arr*=int(a)
        if name.startswith('*') or name.startswith('(*'): return 8*arr
        return s.tlen[ft]*arr
    def block_struct(s,b): return s.types[s.structs[b[1]][0]]
    def get(s,stype,base,field):
        off,ft,name,size=s.layout[stype][field]; p=base+off; t=s.types[ft]
        if name.startswith('*'): return struct.unpack_from('<Q',s.d,p)[0]
        arr=re.findall(r'\[(\d+)\]',name)
        fmt={'char':'b','uchar':'B','short':'h','ushort':'H','int':'i','uint':'I','float':'f','double':'d','int64_t':'q','uint64_t':'Q','int8_t':'b','uint8_t':'B','int16_t':'h','int32_t':'i','uint32_t':'I'}.get(t)
        if t=='char' and arr: return s.d[p:p+size].split(b'\0')[0].decode('utf8','replace')
        if fmt is None: return p   # 중첩 구조체 → 주소 반환
        cnt=size//struct.calcsize(fmt)
        v=struct.unpack_from('<%d%s'%(cnt,fmt),s.d,p); return v if cnt>1 else v[0]
    def deref(s,ptr): return s.byold.get(ptr)
