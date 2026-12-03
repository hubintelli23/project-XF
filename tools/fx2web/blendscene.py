import os
# 블렌드 파일의 오브젝트 · 컬렉션 · 오브젝트 애니메이션 읽기
import sys, struct, math, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from blendparse import Blend

class Scene:
    def __init__(s, raw):
        b = s.b = Blend(raw)
        s.blk = lambda p: b.deref(p) if p else None
        s.obs = {}; s.byptr = {}
        for x in b.blocks:
            if x[0] != b'OB\x00\x00': continue
            p = x[5]; name = s.idname(p)
            o = {'name': name, 'ptr': x[2], 'type': b.get('Object', p, 'type'), 'parent_ptr': b.get('Object', p, 'parent'),
                 'loc': list(b.get('Object', p, 'loc')), 'rot': list(b.get('Object', p, 'rot')), 'size': list(b.get('Object', p, 'size')),
                 'rotmode': b.get('Object', p, 'rotmode'), 'quat': list(b.get('Object', p, 'quat')),
                 'parentinv': np.array(b.get('Object', p, 'parentinv')).reshape(4, 4).T,
                 'restrict': b.get('Object', p, 'restrictflag'), 'curves': s.action_curves(b.get('Object', p, 'adt')),
                 'psys': len(s.lb(p, 'Object', 'particlesystem'))}
            s.obs[name] = o; s.byptr[x[2]] = o
        for o in s.obs.values():
            par = s.byptr.get(o['parent_ptr']); o['parent'] = par['name'] if par else None
        s.cols = {}
        for x in b.blocks:
            if x[0] != b'GR\x00\x00': continue
            p = x[5]
            obs = [s.byptr[b.get('CollectionObject', g[5], 'ob')]['name'] for g in s.lb(p, 'Collection', 'gobject') if b.get('CollectionObject', g[5], 'ob') in s.byptr]
            kids = [s.idname(s.blk(b.get('CollectionChild', c[5], 'collection'))[5]) for c in s.lb(p, 'Collection', 'children')]
            s.cols[s.idname(p)] = {'obs': obs, 'kids': kids}
        sc = [x for x in b.blocks if x[0] == b'SC\x00\x00'][0]
        r = b.get('Scene', sc[5], 'r')
        s.fps = b.get('RenderData', r, 'frs_sec') / max(b.get('RenderData', r, 'frs_sec_base'), 1e-6)
    def idname(s, p): return s.b.get('ID', p, 'name')[2:]
    def lb(s, base, stype, field):
        b = s.b; lbp = b.get(stype, base, field); first = b.get('ListBase', lbp, 'first'); out = []
        while first:
            x = s.blk(first)
            if not x: break
            out.append(x); st = b.block_struct(x); st = st if 'next' in b.layout[st] else 'ModifierData'
            first = b.get(st, x[5], 'next')
        return out
    def ptrarr(s, ptr, n):
        x = s.blk(ptr)
        if not x or n <= 0: return []
        return [struct.unpack_from('<Q', s.b.d, x[5] + 8 * i)[0] for i in range(min(n, x[3] // 8))]
    def action_curves(s, adt):
        b = s.b; a = s.blk(adt)
        if not a: return []
        act = s.blk(b.get('AnimData', a[5], 'action'))
        if not act or act[0] != b'AC\x00\x00': return []
        A = act[5]; out = []
        for k in s.ptrarr(b.get('bAction', A, 'strip_keyframe_data_array'), b.get('bAction', A, 'strip_keyframe_data_array_num')):
            kx = s.blk(k)
            if not kx: continue
            for cbp in s.ptrarr(b.get('ActionStripKeyframeData', kx[5], 'channelbag_array'), b.get('ActionStripKeyframeData', kx[5], 'channelbag_array_num')):
                cx = s.blk(cbp)
                if not cx: continue
                for fp in s.ptrarr(b.get('ActionChannelBag', cx[5], 'fcurve_array'), b.get('ActionChannelBag', cx[5], 'fcurve_array_num')):
                    fx = s.blk(fp)
                    if not fx or b.block_struct(fx) != 'FCurve': continue
                    F = fx[5]; px = s.blk(b.get('FCurve', F, 'rna_path'))
                    path = b.d[px[5]:px[5] + px[3]].split(b'\0')[0].decode() if px else ''
                    n = b.get('FCurve', F, 'totvert'); bz = s.blk(b.get('FCurve', F, 'bezt')); keys = []
                    bs = b.tlen[b.structs[b.sidx['BezTriple']][0]]
                    for i in range(n if bz else 0):
                        e = bz[5] + i * bs; v = b.get('BezTriple', e, 'vec')
                        keys.append([v[3], v[4], v[0], v[1], v[6], v[7], b.get('BezTriple', e, 'ipo')])
                    out.append({'path': path, 'index': b.get('FCurve', F, 'array_index'), 'keys': keys, 'extend': b.get('FCurve', F, 'extend')})
        return out

def euler_m(r, mode=1):
    cx, cy, cz = [math.cos(a) for a in r]; sx, sy, sz = [math.sin(a) for a in r]
    Rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]]); Ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]]); Rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    order = {1: 'XYZ', 2: 'XZY', 3: 'YXZ', 4: 'YZX', 5: 'ZXY', 6: 'ZYX'}.get(mode, 'XYZ')
    M = np.eye(3)
    for ax in order: M = {'X': Rx, 'Y': Ry, 'Z': Rz}[ax] @ M
    return M
def quat_m(q):
    w, x, y, z = q
    return np.array([[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)], [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)], [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]])
def local_m(o, loc=None, rot=None, size=None):
    loc = o['loc'] if loc is None else loc; rot = o['rot'] if rot is None else rot; size = o['size'] if size is None else size
    M = np.eye(4)
    R = quat_m(o['quat']) if o['rotmode'] == 0 else euler_m(rot, o['rotmode'])
    M[:3, :3] = R @ np.diag(size); M[:3, 3] = loc; return M
def world_m(sc, name):
    o = sc.obs[name]; L = local_m(o)
    if o['parent']: return world_m(sc, o['parent']) @ o['parentinv'] @ L
    return L

def read_mesh(sc, obname):
    """모디파이어 없는 단순 메시를 .blend 에서 직접 읽음 (Blender 4.x · 5.x 속성 저장 방식)"""
    b = sc.b; o = sc.obs[obname]
    ob = [x for x in b.blocks if x[2] == o['ptr']][0]
    me = sc.blk(b.get('Object', ob[5], 'data'))
    if not me or me[0] != b'ME\x00\x00': return None
    # Blender 5: ID 마다 포인터 주소가 따로 매겨짐 → 이 메시 블록 뒤의 DATA 블록들에서만 찾음
    i0 = next(k for k, x in enumerate(b.blocks) if x is me); local = {}
    for x in b.blocks[i0 + 1:]:
        if x[0] != b'DATA': break
        local[x[2]] = x
    blk = lambda q: local.get(q) if q else None
    p = me[5]; nv = b.get('Mesh', p, 'totvert'); npoly = b.get('Mesh', p, 'totpoly'); nl = b.get('Mesh', p, 'totloop')
    attrs = {}
    if 'attribute_storage' in b.layout['Mesh']:
        ast = b.get('Mesh', p, 'attribute_storage'); arr = blk(b.get('AttributeStorage', ast, 'dna_attributes'))
        n = b.get('AttributeStorage', ast, 'dna_attributes_num'); asz = b.tlen[b.structs[b.sidx['Attribute']][0]]
        for i in range(n if arr else 0):
            e = arr[5] + i * asz; nm = blk(b.get('Attribute', e, 'name')); name = b.d[nm[5]:nm[5] + nm[3]].split(b'\0')[0].decode()
            ad = blk(b.get('Attribute', e, 'data'))
            if not ad: continue
            dd = blk(b.get('AttributeArray', ad[5], 'data'))
            if not dd: continue
            attrs[name] = (b.get('Attribute', e, 'data_type'), b.get('Attribute', e, 'domain'), b.d[dd[5]:dd[5] + dd[3]])
    if 'position' not in attrs: return None
    P = np.frombuffer(attrs['position'][2], np.float32)[:nv * 3].reshape(nv, 3)
    cv = np.frombuffer(attrs['.corner_vert'][2], np.int32)[:nl]
    offs = blk(b.get('Mesh', p, 'poly_offset_indices'))
    po = np.frombuffer(b.d[offs[5]:offs[5] + offs[3]], np.int32)[:npoly + 1]
    uv = None
    for name, (dt, dom, raw) in attrs.items():
        if dom == 3 and not name.startswith('.') and len(raw) >= nl * 8 and dt == 6: uv = np.frombuffer(raw, np.float32)[:nl * 2].reshape(nl, 2); break
    if uv is None: uv = np.zeros((nl, 2), np.float32)
    corner_P = P[cv]
    tris = []; nrm = np.zeros((nl, 3), np.float32)
    for f in range(npoly):
        s, e = po[f], po[f + 1]
        fn = np.cross(corner_P[s + 1] - corner_P[s], corner_P[s + 2] - corner_P[s]); fn = fn / (np.linalg.norm(fn) or 1)
        nrm[s:e] = fn
        for k in range(s + 1, e - 1): tris.append((s, k, k + 1))
    mats = []
    arrm = blk(b.get('Mesh', p, 'mat'))
    matname = {x[2]: sc.idname(x[5]) for x in b.blocks if x[0] == b'MA\x00\x00'}
    for i in range(b.get('Mesh', p, 'totcol')):
        mp = struct.unpack_from('<Q', b.d, arrm[5] + 8 * i)[0]; mats.append(matname.get(mp))
    # 오브젝트 머티리얼 슬롯(오브젝트에 링크된 경우) 우선
    oarr = sc.blk(b.get('Object', ob[5], 'mat'))
    if oarr:
        for i in range(min(b.get('Object', ob[5], 'totcol'), len(mats) or 1)):
            mp = struct.unpack_from('<Q', b.d, oarr[5] + 8 * i)[0]
            if mp in matname:
                if i < len(mats): mats[i] = matname[mp]
                else: mats.append(matname[mp])
    return {'P': corner_P.astype(np.float32), 'N': nrm, 'UV': uv.astype(np.float32), 'tris': {0: np.array(tris, np.int64)}, 'mats': mats}
