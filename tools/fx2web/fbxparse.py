import struct, zlib, numpy as np
class Node:
    def __init__(s,name,props,children): s.name=name; s.props=props; s.children=children
    def find(s,n): return [c for c in s.children if c.name==n]
    def first(s,n):
        r=s.find(n); return r[0] if r else None
def parse(path):
    d=open(path,'rb').read(); ver=struct.unpack_from('<I',d,23)[0]; big=ver>=7500
    def rd(pos):
        if big: end,np_,pl=struct.unpack_from('<QQQ',d,pos); pos+=24
        else: end,np_,pl=struct.unpack_from('<III',d,pos); pos+=12
        nl=d[pos]; pos+=1; name=d[pos:pos+nl].decode('latin1'); pos+=nl
        if end==0: return None,pos
        props=[]
        for _ in range(np_):
            t=chr(d[pos]); pos+=1
            if t=='Y': props.append(struct.unpack_from('<h',d,pos)[0]); pos+=2
            elif t=='C': props.append(bool(d[pos])); pos+=1
            elif t=='I': props.append(struct.unpack_from('<i',d,pos)[0]); pos+=4
            elif t=='F': props.append(struct.unpack_from('<f',d,pos)[0]); pos+=4
            elif t=='D': props.append(struct.unpack_from('<d',d,pos)[0]); pos+=8
            elif t=='L': props.append(struct.unpack_from('<q',d,pos)[0]); pos+=8
            elif t in 'fdlib':
                n,enc,cl=struct.unpack_from('<III',d,pos); pos+=12; raw=d[pos:pos+cl]; pos+=cl
                if enc: raw=zlib.decompress(raw)
                props.append(np.frombuffer(raw,{'f':'<f4','d':'<f8','l':'<i8','i':'<i4','b':'u1'}[t]).copy())
            elif t in 'SR':
                n=struct.unpack_from('<I',d,pos)[0]; pos+=4; v=d[pos:pos+n]; pos+=n
                props.append(v.decode('utf8','replace') if t=='S' else v)
        ch=[]
        while pos<end:
            c,pos2=rd(pos)
            if c is None: pos=pos2; break
            ch.append(c); pos=pos2
        return Node(name,props,ch),end
    pos=27; top=[]
    while pos<len(d)-200:
        n,pos=rd(pos)
        if n is None: break
        top.append(n)
    return Node('root',[],top)
def p70(node):
    out={}
    pp=node.first('Properties70')
    if pp:
        for p in pp.find('P'): out[p.props[0]]=p.props[4:]
    return out
