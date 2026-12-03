# FBX(7.4/7.5 바이너리)에서 메시 오브젝트별 지오메트리(모디파이어 적용 상태)를 읽음
import sys, numpy as np
sys.path.insert(0, __import__('os').path.dirname(__import__('os').path.abspath(__file__)))
import fbxparse

def _objs(path):
    r = fbxparse.parse(path); top = r.children
    T = {t.name: t for t in top}
    objs = {o.props[0]: o for o in T['Objects'].children}
    conns = [(c.props[0], c.props[1], c.props[2]) for c in T['Connections'].children if c.name == 'C']
    return objs, conns

def _nm(o): return o.props[1].split('\x00')[0]

def load(path):
    objs, conns = _objs(path)
    kids = {}
    for kind, a, bb in conns:
        if kind == 'OO': kids.setdefault(bb, []).append(a)
    out = {}
    for oid, o in objs.items():
        if o.name != 'Model' or o.props[2] != 'Mesh': continue
        geo = [objs[k] for k in kids.get(oid, []) if k in objs and objs[k].name == 'Geometry']
        mats = [_nm(objs[k]) for k in kids.get(oid, []) if k in objs and objs[k].name == 'Material']
        if not geo: continue
        g = geo[0]
        V = g.first('Vertices').props[0].reshape(-1, 3)
        PVI = g.first('PolygonVertexIndex').props[0]
        if len(PVI) == 0: continue
        corner_v = np.where(PVI < 0, -PVI - 1, PVI)
        ends = np.where(PVI < 0)[0]
        starts = np.concatenate([[0], ends[:-1] + 1])
        def layer(name, key, idxkey):
            L = g.first(name)
            if not L: return None
            data = L.first(key).props[0]
            mp = L.first('MappingInformationType').props[0]; rf = L.first('ReferenceInformationType').props[0]
            ix = L.first(idxkey).props[0] if L.first(idxkey) else None
            return data, mp, rf, ix
        N = layer('LayerElementNormal', 'Normals', 'NormalsIndex')
        U = layer('LayerElementUV', 'UV', 'UVIndex')
        M = layer('LayerElementMaterial', 'Materials', None)
        nc = len(PVI)
        def per_corner(L, comp):
            if L is None: return None
            data, mp, rf, ix = L; data = data.reshape(-1, comp)
            if mp == 'ByPolygonVertex':
                return data[ix] if (rf == 'IndexToDirect' and ix is not None) else data[:nc]
            if mp in ('ByVertice', 'ByVertex'):
                return data[ix][corner_v] if (rf == 'IndexToDirect' and ix is not None) else data[corner_v]
            return None
        nrm = per_corner(N, 3); uv = per_corner(U, 2)
        if nrm is None: nrm = np.tile([0, 0, 1.0], (nc, 1))
        if uv is None: uv = np.zeros((nc, 2))
        pm = np.zeros(len(starts), int)
        if M is not None:
            data = M[0]
            if M[1] == 'ByPolygon': pm = data[:len(starts)].astype(int)
            else: pm[:] = int(data[0]) if len(data) else 0
        tris = {}
        for pi, (s, e) in enumerate(zip(starts, ends)):
            for k in range(s + 1, e): tris.setdefault(int(pm[pi]), []).append((s, k, k + 1))
        out[_nm(o)] = {'P': V[corner_v].astype(np.float32), 'N': nrm.astype(np.float32), 'UV': uv.astype(np.float32),
                       'tris': {k: np.array(v, np.int64) for k, v in tris.items()}, 'mats': mats}
    return out

if __name__ == '__main__':
    for f in sys.argv[1:]:
        for k, v in load(f).items(): print(f, k, v['P'].shape, {m: len(t) for m, t in v['tris'].items()}, v['mats'], v['P'].min(0).round(2), v['P'].max(0).round(2))
