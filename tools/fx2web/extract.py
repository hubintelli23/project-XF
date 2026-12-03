import json, struct, sys, os
from blendparse import Blend
RAW=sys.argv[1] if len(sys.argv)>1 else 'aaa_raw.blend'; OUTJ=sys.argv[2] if len(sys.argv)>2 else 'materials.json'
b=Blend(RAW)
def idname(p): return b.get('ID',p,'name')[2:]
def blk(ptr): return b.deref(ptr)
def lb(base, stype, field):
    lbp=b.get(stype,base,field); first=b.get('ListBase',lbp,'first'); out=[]
    while first:
        x=blk(first)
        if not x: break
        out.append(x); first=b.get(b.block_struct(x),x[5],'next')
    return out
images={}
for x in b.blocks:
    if x[0]==b'IM\x00\x00':
        p=x[5]; images[x[2]]={'name':idname(p),'path':b.get('Image',p,'name'),'packed':bool(b.get('Image',p,'packedfile')),'source':b.get('Image',p,'source')}
libs=[b.get('Library',x[5],'name') for x in b.blocks if x[0]==b'LI\x00\x00']
def sockval(s):
    dv=b.get('bNodeSocket',s,'default_value'); t=b.get('bNodeSocket',s,'idname')
    if not dv: return None
    x=blk(dv); 
    if not x: return None
    st=b.block_struct(x)
    if st in('bNodeSocketValueFloat','bNodeSocketValueInt','bNodeSocketValueBoolean'): v=b.get(st,x[5],'value'); return round(v,4) if isinstance(v,float) else v
    if st in('bNodeSocketValueRGBA','bNodeSocketValueVector'): return [round(v,4) for v in b.get(st,x[5],'value')]
    if st=='bNodeSocketValueMenu': return b.get(st,x[5],'value')
    return st
def tree(ptr, depth=0):
    x=blk(ptr)
    if not x: return None
    p=x[5]; nodes=[]; nodemap={}
    for n in lb(p,'bNodeTree','nodes'):
        q=n[5]; node={'idname':b.get('bNode',q,'idname'),'name':b.get('bNode',q,'name'),'label':b.get('bNode',q,'label'),
             'loc':[round(v) for v in b.get('bNode',q,'location')], 'custom1':b.get('bNode',q,'custom1'),'custom2':b.get('bNode',q,'custom2'),'in':{},'out':[]}
        for s in lb(q,'bNode','inputs'):
            sp=s[5]
            node['in'][b.get('bNodeSocket',sp,'identifier')]=sockval(sp)
        node['out']=[b.get('bNodeSocket',s[5],'identifier') for s in lb(q,'bNode','outputs')]
        node['outval']={b.get('bNodeSocket',s[5],'identifier'):sockval(s[5]) for s in lb(q,'bNode','outputs')}
        node['flag']=b.get('bNode',q,'flag')
        idp=b.get('bNode',q,'id')
        if idp and idp in images: node['image']=images[idp]['name']
        elif idp and blk(idp): node['id']=idname(blk(idp)[5]); 
        sto=b.get('bNode',q,'storage'); sx=blk(sto) if sto else None
        if sx:
            st=b.block_struct(sx); node['storage_type']=st
            if st!='ColorBand':
                props={}
                for k,(off,ft,nm,sz) in b.layout[st].items():
                    if k in('base','_pad','_pad0','_pad1') or nm.startswith('*'): continue
                    try:
                        v=b.get(st,sx[5],k)
                        if isinstance(v,(int,float,str)): props[k]=v
                    except Exception: pass
                node['props']=props
            if st=='ColorBand':
                tot=b.get(st,sx[5],'tot'); dp=b.get(st,sx[5],'data'); off,ft,nm,sz=b.layout['ColorBand']['data']
                ramp=[]; base=sx[5]+off; cb=b.tlen[b.structs[b.sidx['CBData']][0]]
                for i in range(tot): e=base+i*cb; ramp.append([round(b.get('CBData',e,k),3) for k in('pos','r','g','b','a')])
                node['ramp']=ramp; node['interp']=b.get(st,sx[5],'ipotype')
        if node['idname']=='ShaderNodeGroup' and idp and depth<3: node['group']=tree(idp,depth+1)
        nodes.append(node); nodemap[n[2]]=node['name']
    links=[]
    sockname={}
    for n in lb(p,'bNodeTree','nodes'):
        for s in lb(n[5],'bNode','inputs')+lb(n[5],'bNode','outputs'): sockname[s[2]]=b.get('bNodeSocket',s[5],'identifier')
    for l in lb(p,'bNodeTree','links'):
        q=l[5]; links.append([nodemap.get(b.get('bNodeLink',q,'fromnode')),sockname.get(b.get('bNodeLink',q,'fromsock')),nodemap.get(b.get('bNodeLink',q,'tonode')),sockname.get(b.get('bNodeLink',q,'tosock')),b.get('bNodeLink',q,'flag')])
    return {'name':idname(p) if b.block_struct(x)=='bNodeTree' and x[0]!=b'DATA' else None,'nodes':nodes,'links':links}
import struct as _st
def ptrarr(ptr,n):
    x=blk(ptr)
    if not x or n<=0: return []
    return [_st.unpack_from('<Q',b.d,x[5]+8*i)[0] for i in range(n) if x[5]+8*i+8<=len(b.d)]
def anim(ntp):
    a=blk(b.get('bNodeTree',ntp,'adt'))
    if not a: return []
    act=blk(b.get('AnimData',a[5],'action'))
    if not act or act[0]!=b'AC\x00\x00': return []
    A=act[5]; out=[]
    for k in ptrarr(b.get('bAction',A,'strip_keyframe_data_array'), b.get('bAction',A,'strip_keyframe_data_array_num')):
        kx=blk(k)
        if not kx: continue
        for cbp in ptrarr(b.get('ActionStripKeyframeData',kx[5],'channelbag_array'), b.get('ActionStripKeyframeData',kx[5],'channelbag_array_num')):
            cx=blk(cbp)
            if not cx: continue
            for fp in ptrarr(b.get('ActionChannelBag',cx[5],'fcurve_array'), b.get('ActionChannelBag',cx[5],'fcurve_array_num')):
                fx=blk(fp)
                if not fx or b.block_struct(fx)!='FCurve': continue
                F=fx[5]; px=blk(b.get('FCurve',F,'rna_path')); path=b.d[px[5]:px[5]+px[3]].split(b'\0')[0].decode() if px else ''
                n=b.get('FCurve',F,'totvert'); bz=blk(b.get('FCurve',F,'bezt')); keys=[]
                bs=b.tlen[b.structs[b.sidx['BezTriple']][0]]
                for i in range(n if bz else 0):
                    e=bz[5]+i*bs; v=b.get('BezTriple',e,'vec')
                    keys.append([round(v[3],3),round(v[4],5),round(v[0],3),round(v[1],5),round(v[6],3),round(v[7],5),b.get('BezTriple',e,'ipo')])
                out.append({'path':path,'index':b.get('FCurve',F,'array_index'),'keys':keys,'extend':b.get('FCurve',F,'extend'),'has_mod':bool(b.get('FCurve',F,'modifiers'))})
    return out
mats=[]
for x in b.blocks:
    if x[0]!=b'MA\x00\x00': continue
    p=x[5]; m={'name':idname(p),'lib':bool(b.get('ID',p,'lib')),'users':b.get('ID',p,'us'),'color':[round(b.get('Material',p,k),3) for k in 'rgba'],
       'metallic':round(b.get('Material',p,'metallic'),3),'roughness':round(b.get('Material',p,'roughness'),3),'blend_method':b.get('Material',p,'blend_method'),'surface_render_method':b.get('Material',p,'surface_render_method')}
    nt=b.get('Material',p,'nodetree'); m['tree']=tree(nt) if nt else None
    m['anim']=anim(blk(nt)[5]) if nt and blk(nt) else []
    mats.append(m)
matname={x[2]:idname(x[5]) for x in b.blocks if x[0]==b'MA\x00\x00'}
ts={}
for x in b.blocks:
    if x[0]!=b'ME\x00\x00': continue
    p=x[5]; n=b.get('Mesh',p,'totcol'); arr=blk(b.get('Mesh',p,'mat'))
    if not arr: continue
    loc=[round(v,5) for v in b.get('Mesh',p,'loc')]; size=[round(v,5) if v!=0 else 1 for v in b.get('Mesh',p,'size')]
    for i in range(n):
        mp=struct.unpack_from('<Q',b.d,arr[5]+8*i)[0]
        if mp in matname and matname[mp] not in ts: ts[matname[mp]]={'loc':loc,'size':size}
sc=[x for x in b.blocks if x[0]==b'SC\x00\x00']
fps=24.0; f0=1.0
if sc:
    r=b.get('Scene',sc[0][5],'r'); fps=b.get('RenderData',r,'frs_sec')/max(b.get('RenderData',r,'frs_sec_base'),1e-6); f0=float(b.get('RenderData',r,'sfra'))
json.dump({'libs':libs,'images':list(images.values()),'materials':mats,'texspace':ts,'fps':fps,'frameStart':f0},open(OUTJ,'w'),ensure_ascii=False,indent=1)
print(len(mats),'materials', 'libs',libs); print(json.dumps(list(images.values()),ensure_ascii=False,indent=0)[:1500])
