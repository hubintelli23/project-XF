# XF — 블렌더 이펙트(.blend + 컬렉션별 FBX) → 웹 게임용 이펙트 데이터  (v0.6.5)
#   머티리얼(셰이더 노드 · 노드 키 애니메이션) · 오브젝트 위치 · 키 · 파티클 시스템은 .blend 에서,
#   모양(모디파이어가 적용된 메시)은 FBX 에서 가져온다. (FBX 가 없는 단순 메시는 .blend 에서 직접)
# 사용법: python fx2web.py XF_Skills.blend FBX폴더(하위 폴더 포함) 출력폴더
import sys, os, json, base64, math, re, io, struct, glob, random
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from blendscene import Scene, world_m, local_m, read_mesh, euler_m
import fbxgeo

# FBX 파일 이름 → 웹 이펙트 id  (컬렉션은 FBX 안의 오브젝트 이름으로 자동으로 찾음)
IDS = {
    's1': 'synthe_c1', 's2': 'synthe_c2', 's3': 'synthe_c3', 's4': 'synthe_c4', 'ss': 'synthe_heavy', 'sj': 'synthe_air',
    'ssj': 'synthe_plunge', 'sa1': 'synthe_skill1', 'sa2': 'synthe_skill2', 'su': 'synthe_ult',
    'z1': 'zero_c1', 'z2': 'zero_c2', 'z3': 'zero_c3', 'z4': 'zero_c4', 'zs': 'zero_heavy', 'zj': 'zero_air',
    'zsj': 'zero_plunge', 'za1': 'zero_skill1', 'za2': 'zero_skill2', 'zu': 'zero_ult',
    'h1': 'harm_c1', 'h2': 'harm_c2', 'h3': 'harm_c3', 'h4': 'harm_c4', 'hs': 'harm_heavy', 'hj': 'harm_air',
    'hjs': 'harm_plunge', 'ha1': 'harm_skill', 'hu': 'harm_ult',
}
GRAVITY = np.array([0, 0, -9.81])

def unpack_raw(src):
    d = open(src, 'rb').read()
    if d[:4] == b'\x28\xb5\x2f\xfd':
        from xf_blend2unity import zstd_decompress; d = zstd_decompress(d)
    elif d[:2] == b'\x1f\x8b':
        import gzip; d = gzip.decompress(d)
    return d

def b64(a): return base64.b64encode(np.ascontiguousarray(a).tobytes()).decode()

def pack_mesh(g, slot_tris):
    idx = slot_tris.ravel()
    key = np.concatenate([g['P'][idx], g['N'][idx], g['UV'][idx]], 1)
    uniq, inv = np.unique(key.round(5), axis=0, return_inverse=True)
    ind = inv.ravel().astype(np.uint16 if len(uniq) < 65536 else np.uint32)
    return {'P': b64(uniq[:, 0:3].astype(np.float32)), 'N': b64(uniq[:, 3:6].astype(np.float32)), 'UV': b64(uniq[:, 6:8].astype(np.float32)),
            'I': b64(ind), 'i32': bool(ind.dtype == np.uint32), 'nv': int(len(uniq)), 'ni': int(len(ind))}

def main(blend, fbxdir, outdir):
    os.makedirs(outdir, exist_ok=True)
    raw = os.path.join(outdir, '_raw.blend'); open(raw, 'wb').write(unpack_raw(blend))
    mj = os.path.join(outdir, '_materials.json')
    import subprocess
    subprocess.check_call([sys.executable, os.path.join(HERE, 'extract.py'), raw, mj], cwd=HERE, stdout=subprocess.DEVNULL)
    D = json.load(open(mj, encoding='utf-8'))
    _argv = sys.argv; sys.argv = ['convert.py', outdir, mj]
    import convert; convert.D = D
    sys.argv = _argv
    sc = Scene(raw); FPS = sc.fps; b = sc.b
    mats_by_name = {m['name']: m for m in D['materials']}
    texspace = D.get('texspace', {})
    out = {'version': 2, 'fps': FPS, 'effects': {}, 'materials': {}, 'textures': {}}
    used_images = set()

    def add_material(mn):
        if not mn or mn not in mats_by_name: return False
        if mn in out['materials']: return True
        g2 = convert.Gen(mats_by_name[mn]).run()
        props = []
        for p in g2.props:
            curves = {str(k): {'keys': [list(kk[:7]) for kk in c['keys']]} for k, c in p['curves'].items()}
            props.append({'name': p['name'], 'vec': p['vec'], 'def': p['default'], 'curves': curves})
        ts = texspace.get(mn, {'loc': [0, 0, 0], 'size': [1, 1, 1]})
        out['materials'][mn] = {'body': '\n'.join(g2.lines), 'props': props, 'tex': [t['image'] for t in g2.textures],
                                'genLoc': ts['loc'], 'genSize': ts['size'], 'notes': sorted(g2.notes)}
        used_images.update(t['image'] for t in g2.textures)
        return True

    # FBX 전부 읽기 (파티클 모양용 볼트 FBX 포함)
    fbxs = {os.path.splitext(os.path.basename(f))[0]: f for f in glob.glob(os.path.join(fbxdir, '**', '*.fbx'), recursive=True)}
    geo_all = {}
    for k, f in fbxs.items():
        for n, g in fbxgeo.load(f).items(): geo_all.setdefault(n, g)
    def geometry(name):
        if name in geo_all: return geo_all[name]
        try: return read_mesh(sc, name)
        except Exception as e: print('  메시 읽기 실패', name, e); return None

    def allobs(c):
        s = list(sc.cols[c]['obs'])
        for k in sc.cols[c]['kids']: s += allobs(k)
        return s
    psys_of = particle_systems(sc)

    for key, fxid in IDS.items():
        if key not in fbxs: print('FBX 없음:', key); continue
        G = fbxgeo.load(fbxs[key]); names = set(G)
        TF = fbxgeo.transforms(fbxs[key])      # 위치 · 회전 · 크기는 FBX 기준 (FBX 에서 고친 위치가 반영됨)
        def wm(n): return TF[n] if n in TF else world_m(sc, n)
        def wm_at(n, f):
            if n in TF: return TF[n] @ np.linalg.inv(world_m(sc, n)) @ world_at(sc, n, f)
            return world_at(sc, n, f)
        best = max(((len(names & set(allobs(c))), c) for c in sc.cols if sc.cols[c]['obs']), key=lambda x: x[0])
        col = best[1]; obs = sc.cols[col]['obs']
        tops = [n for n in obs if not sc.obs[n]['parent'] or sc.obs[n]['parent'] not in obs]
        def desc(n): return sum(1 for m in obs if is_desc(sc, m, n))
        root = next((n for n in tops if n.strip() == col.strip()), None) or max(tops, key=desc)
        o = wm(root)[:3, 3]; org = np.array([o[0], o[1], 0.0])
        objs = [n for n in G if n in sc.obs]
        # 시간 범위
        fr = []; animated = set()
        for n in objs:
            m = n
            while m:
                if sc.obs[m]['curves']:
                    animated.add(n); fr += [k[0] for cv in sc.obs[m]['curves'] for k in cv['keys']]
                m = sc.obs[m]['parent']
            for mn in G[n]['mats']:
                for c in (mats_by_name[mn].get('anim', []) if mn in mats_by_name else []): fr += [k[0] for k in c['keys']]
        u = sorted(set(fr))
        while len(u) > 2 and u[1] - u[0] > 24: u = u[1:]
        f0 = u[0] if u else 1.0; f1 = u[-1] if u else f0 + FPS
        # 파티클
        parts = []
        for n in objs:
            for ps in psys_of.get(n, []):
                ps = dict(ps)
                if ps['sta'] > f1 or ps['end'] < f0:      # 다른 이펙트 시간대에 맞춰져 있으면 이 이펙트 시작에 맞춤
                    sh = f0 + 2 - ps['sta']; ps['sta'] += sh; ps['end'] += sh
                    print('   파티클 시간 이동:', n, ps['name'], '%+g 프레임' % sh)
                em = particles_for(sc, n, ps, G[n], org, geometry, add_material, FPS, wm(n))
                if em: parts.append(em); f1 = max(f1, em['maxDeath'])
        f1 = max(f1, f0 + 4)
        eff = {'name': col, 'start': f0, 'end': f1, 'dur': (f1 - f0) / FPS, 'objects': [], 'particles': parts}
        for n in objs:
            g = G[n]; mats = []
            if n in animated:
                for f in range(int(math.floor(f0)), int(math.ceil(f1)) + 1):
                    W = wm_at(n, f).copy(); W[:3, 3] -= org; mats.append(W.T.ravel().tolist())
            else:
                W = wm(n).copy(); W[:3, 3] -= org; mats.append(W.T.ravel().tolist())
            for slot, tris in g['tris'].items():
                mn = g['mats'][slot] if slot < len(g['mats']) else (g['mats'][0] if g['mats'] else None)
                if not add_material(mn): continue
                d = pack_mesh(g, tris); d.update({'name': n, 'mat': mn, 'm': [round(v, 5) for v in sum(mats, [])], 'nm': len(mats)})
                eff['objects'].append(d)
        out['effects'][fxid] = eff
        np_ = sum(len(p['birth']) for p in parts)
        print('%-4s → %-34s %-14s 오브젝트 %2d  파티클 %3d  %.2f초' % (key, col, fxid, len(eff['objects']), np_, eff['dur']))
    if used_images:
        os.makedirs(outdir + '/tex', exist_ok=True)
        for im in sorted(used_images):
            fn = export_image(sc, im, outdir + '/tex')
            if fn: out['textures'][im] = 'tex/' + fn
    out['lib'] = open(os.path.join(HERE, 'xf_nodes_lib.glsl'), encoding='utf-8').read()
    out['lib1'] = open(os.path.join(HERE, 'xf_nodes_lib_gl1.glsl'), encoding='utf-8').read()
    js = json.dumps(out, ensure_ascii=False, separators=(',', ':'))
    open(os.path.join(outdir, 'xf_fx.json'), 'w', encoding='utf-8').write(js)
    os.remove(raw); os.remove(mj)
    print('완료:', os.path.join(outdir, 'xf_fx.json'), '%.1f MB' % (len(js) / 1e6), '· 이펙트', len(out['effects']), '· 머티리얼', len(out['materials']))

def is_desc(sc, m, n):
    while m:
        m = sc.obs[m]['parent']
        if m == n: return True
    return False

# ───────── 파티클 시스템
def particle_systems(sc):
    b = sc.b; res = {}
    for x in b.blocks:
        if x[0] != b'OB\x00\x00': continue
        name = sc.idname(x[5])
        for ps in sc.lb(x[5], 'Object', 'particlesystem'):
            part = sc.blk(b.get('ParticleSystem', ps[5], 'part'))
            if not part: continue
            P = part[5]; g = lambda k: b.get('ParticleSettings', P, k)
            grp = sc.blk(g('dup_group')); dob = sc.blk(g('dup_ob'))
            ew = sc.blk(g('effector_weights'))
            res.setdefault(name, []).append({
                'name': sc.idname(P), 'type': g('type'), 'from': g('from'), 'ren_as': g('ren_as'), 'draw': g('draw'), 'flag': g('flag'),
                'sta': g('sta'), 'end': g('end'), 'lifetime': g('lifetime'), 'randlife': g('randlife'), 'totpart': g('totpart'),
                'normfac': g('normfac'), 'randfac': g('randfac'), 'tanfac': g('tanfac'), 'obvel': g('ob_vel'), 'acc': g('acc'),
                'size': g('size'), 'randsize': g('randsize'), 'rotmode': g('rotmode'), 'randrot': g('randrotfac'), 'dampfac': g('dampfac'),
                'grav': b.get('EffectorWeights', ew[5], 'global_gravity') if ew else 1.0, 'seed': b.get('ParticleSystem', ps[5], 'seed'),
                'group': sc.idname(grp[5]) if grp else None, 'ob': sc.idname(dob[5]) if dob else None})
    return res

def quat_from_m(m):
    t = np.trace(m)
    if t > 0: s = math.sqrt(t + 1) * 2; return np.array([s / 4, (m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s, (m[1, 0] - m[0, 1]) / s])
    i = int(np.argmax(np.diag(m)))
    if i == 0: s = math.sqrt(1 + m[0, 0] - m[1, 1] - m[2, 2]) * 2; return np.array([(m[2, 1] - m[1, 2]) / s, s / 4, (m[0, 1] + m[1, 0]) / s, (m[0, 2] + m[2, 0]) / s])
    if i == 1: s = math.sqrt(1 + m[1, 1] - m[0, 0] - m[2, 2]) * 2; return np.array([(m[0, 2] - m[2, 0]) / s, (m[0, 1] + m[1, 0]) / s, s / 4, (m[1, 2] + m[2, 1]) / s])
    s = math.sqrt(1 + m[2, 2] - m[0, 0] - m[1, 1]) * 2; return np.array([(m[1, 0] - m[0, 1]) / s, (m[0, 2] + m[2, 0]) / s, (m[1, 2] + m[2, 1]) / s, s / 4])
def m_from_quat(q):
    w, x, y, z = q / np.linalg.norm(q)
    return np.array([[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)], [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)], [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]])
def slerp(a, b, t):
    d = np.dot(a, b)
    if d < 0: b = -b; d = -d
    if d > .9995: r = a + (b - a) * t; return r / np.linalg.norm(r)
    th = math.acos(d); return (math.sin((1 - t) * th) * a + math.sin(t * th) * b) / math.sin(th)

def particles_for(sc, emitter, ps, g, org, geometry, add_material, FPS, Wem):
    if ps['type'] != 0 or ps['ren_as'] not in (7, 8): return None          # 방출형 · 오브젝트/컬렉션 표시만
    if ps['ren_as'] == 8 and ps['group'] and ps['group'] in sc.cols: proto_names = sc.cols[ps['group']]['obs']
    elif ps['ren_as'] == 7 and ps['ob']: proto_names = [ps['ob']]
    else: return None
    rot_ob = bool(ps['draw'] & 128); rand_gr = bool(ps['draw'] & 1024); use_rot = bool(ps['flag'] & 512)
    protos = []
    for pn in proto_names:
        pg = geometry(pn)
        if pg is None or pn not in sc.obs: continue
        o = sc.obs[pn]; L = local_m(o)
        R = L[:3, :3] if rot_ob else np.diag(o['size'])
        for slot, tris in pg['tris'].items():
            mn = pg['mats'][slot] if slot < len(pg['mats']) else (pg['mats'][0] if pg['mats'] else None)
            if not add_material(mn): continue
            d = pack_mesh(pg, tris); d.update({'name': pn, 'mat': mn, 'obj': proto_names.index(pn), 'r': R.T.ravel().round(5).tolist()})
            protos.append(d)
    if not protos: return None
    nobj = len(proto_names)
    # 방출면 (모디파이어 적용된 FBX 메시, 원점 기준 월드)
    W = Wem.copy(); W[:3, 3] -= org
    tri = np.concatenate(list(g['tris'].values()))
    A = (g['P'][tri[:, 0]] @ W[:3, :3].T + W[:3, 3]); B = (g['P'][tri[:, 1]] @ W[:3, :3].T + W[:3, 3]); C = (g['P'][tri[:, 2]] @ W[:3, :3].T + W[:3, 3])
    area = np.linalg.norm(np.cross(B - A, C - A), axis=1) / 2
    if area.sum() <= 0: return None
    nrm = np.cross(B - A, C - A); nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-9)
    rng = random.Random(1000 + ps['seed'] * 7 + __import__('zlib').crc32(emitter.encode()) % 1000)
    n = ps['totpart']; out = {'emitter': emitter, 'protos': protos, 'nobj': nobj, 'pick': rand_gr,
                              'grav': (GRAVITY * ps['grav'] + np.array(ps['acc'])).round(4).tolist(), 'birth': [], 'death': [], 'p': [], 'v': [], 'r': [], 'obj': []}
    cdf = np.cumsum(area) / area.sum()
    for i in range(n):
        birth = ps['sta'] + ((rng.random() if ps['flag'] & 128 else (i + .5) / n) * (ps['end'] - ps['sta']))
        life = ps['lifetime'] * (1 - ps['randlife'] * rng.random())
        f = int(np.searchsorted(cdf, rng.random())); f = min(f, len(tri) - 1)
        u, v = rng.random(), rng.random()
        if u + v > 1: u, v = 1 - u, 1 - v
        p = A[f] + (B[f] - A[f]) * u + (C[f] - A[f]) * v; nn = nrm[f]
        vel = nn * ps['normfac'] + np.array([rng.uniform(-1, 1) for _ in range(3)]) * ps['randfac']
        size = ps['size'] * (1 - ps['randsize'] * rng.random())
        if use_rot:
            # 블렌더 회전 모드 '법선': 입자의 X 축을 면 법선 쪽으로
            t = B[f] - A[f]; t = t - nn * np.dot(t, nn); t /= (np.linalg.norm(t) or 1)
            R = np.stack([nn, t, np.cross(nn, t)], 1)
            if ps['randrot'] > 0:
                rq = np.array([rng.gauss(0, 1) for _ in range(4)]); rq /= np.linalg.norm(rq)
                R = m_from_quat(slerp(quat_from_m(R), rq, ps['randrot']))
        else: R = np.eye(3)
        out['birth'].append(round(birth, 3)); out['death'].append(round(birth + life, 3))
        out['p'] += p.round(4).tolist(); out['v'] += vel.round(4).tolist()
        out['r'] += (R * size).T.ravel().round(4).tolist()
        out['obj'].append(rng.randrange(nobj) if rand_gr else -1)
    out['maxDeath'] = max(out['death'])
    return out

def eval_fcurve(keys, f):
    if not keys: return 0.0
    if f <= keys[0][0]: return keys[0][1]
    if f >= keys[-1][0]: return keys[-1][1]
    for a, b in zip(keys, keys[1:]):
        if a[0] <= f <= b[0]:
            if a[6] == 0: return a[1]
            if a[6] == 1: return a[1] + (b[1] - a[1]) * (f - a[0]) / max(b[0] - a[0], 1e-9)
            p0, p1, p2, p3 = (a[0], a[1]), (a[4], a[5]), (b[2], b[3]), (b[0], b[1])
            lo, hi = 0.0, 1.0
            for _ in range(30):
                u = (lo + hi) / 2; x = (1-u)**3*p0[0] + 3*(1-u)**2*u*p1[0] + 3*(1-u)*u*u*p2[0] + u**3*p3[0]
                if x < f: lo = u
                else: hi = u
            u = (lo + hi) / 2
            return (1-u)**3*p0[1] + 3*(1-u)**2*u*p1[1] + 3*(1-u)*u*u*p2[1] + u**3*p3[1]
    return keys[-1][1]

def world_at(sc, name, f):
    o = sc.obs[name]
    loc, rot, size = list(o['loc']), list(o['rot']), list(o['size'])
    for c in o['curves']:
        v = eval_fcurve(c['keys'], f)
        if c['path'] == 'location': loc[c['index']] = v
        elif c['path'] == 'rotation_euler': rot[c['index']] = v
        elif c['path'] == 'scale': size[c['index']] = v
    L = local_m(o, loc, rot, size)
    if o['parent']: return world_at(sc, o['parent'], f) @ o['parentinv'] @ L
    return L

def export_image(sc, name, outdir):
    b = sc.b
    for x in b.blocks:
        if x[0] != b'IM\x00\x00' or sc.idname(x[5]) != name: continue
        p = x[5]; pf = b.get('Image', p, 'packedfile')
        if not pf:
            for ipf in sc.lb(p, 'Image', 'packedfiles'):
                pf = b.get('ImagePackedFile', ipf[5], 'packedfile')
                if pf: break
        pfx = sc.blk(pf)
        if not pfx: print('  이미지 데이터 없음(외부 파일):', name); return None
        size = b.get('PackedFile', pfx[5], 'size'); dp = sc.blk(b.get('PackedFile', pfx[5], 'data'))
        data = b.d[dp[5]:dp[5] + size]
        from PIL import Image
        I = Image.open(io.BytesIO(data)); I.load()
        if max(I.size) > 1024: I.thumbnail((1024, 1024), Image.LANCZOS)
        fn = re.sub(r'[^0-9A-Za-z_\-]', '_', name)
        if I.mode in ('RGBA', 'LA', 'P'): fn += '.png'; I.convert('RGBA').save(os.path.join(outdir, fn), optimize=True)
        else: fn += '.jpg'; I.convert('RGB').save(os.path.join(outdir, fn), quality=88)
        return fn
    return None

if __name__ == '__main__':
    if len(sys.argv) < 4: print('python fx2web.py 이펙트.blend FBX폴더 출력폴더'); sys.exit(1)
    main(*sys.argv[1:4])
