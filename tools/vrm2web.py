# VRM(1.0) → 웹 게임용 가벼운 GLB
#  - 텍스처 포함(최대 1024px), 표정 모핑 제거, 흔들림(스프링) 본 · 손가락 본을 몸 뼈 22개로 합침
#  - 결과는 표준 glTF 2.0 GLB (블렌더 · 다른 뷰어에서도 열림)
import json, struct, sys, io, numpy as np
from PIL import Image

KEEP = ['hips', 'spine', 'chest', 'upperChest', 'neck', 'head',
        'leftShoulder', 'leftUpperArm', 'leftLowerArm', 'leftHand', 'rightShoulder', 'rightUpperArm', 'rightLowerArm', 'rightHand',
        'leftUpperLeg', 'leftLowerLeg', 'leftFoot', 'leftToes', 'rightUpperLeg', 'rightLowerLeg', 'rightFoot', 'rightToes']
CT = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
NC = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT4': 16}

def quat_to_m(q):
    x, y, z, w = q
    return np.array([[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)], [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)], [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]])
def m_to_quat(m):
    t = np.trace(m)
    if t > 0: s = np.sqrt(t+1)*2; return np.array([(m[2,1]-m[1,2])/s, (m[0,2]-m[2,0])/s, (m[1,0]-m[0,1])/s, s/4])
    i = int(np.argmax(np.diag(m)))
    if i == 0: s = np.sqrt(1+m[0,0]-m[1,1]-m[2,2])*2; return np.array([s/4, (m[0,1]+m[1,0])/s, (m[0,2]+m[2,0])/s, (m[2,1]-m[1,2])/s])
    if i == 1: s = np.sqrt(1+m[1,1]-m[0,0]-m[2,2])*2; return np.array([(m[0,1]+m[1,0])/s, s/4, (m[1,2]+m[2,1])/s, (m[0,2]-m[2,0])/s])
    s = np.sqrt(1+m[2,2]-m[0,0]-m[1,1])*2; return np.array([(m[0,2]+m[2,0])/s, (m[1,2]+m[2,1])/s, s/4, (m[1,0]-m[0,1])/s])
def node_local(n):
    if 'matrix' in n: return np.array(n['matrix']).reshape(4, 4).T
    M = np.eye(4); R = quat_to_m(n.get('rotation', [0, 0, 0, 1])); S = np.diag(n.get('scale', [1, 1, 1]))
    M[:3, :3] = R @ S; M[:3, 3] = n.get('translation', [0, 0, 0]); return M

def convert(src, dst, maxtex=1024):
    d = open(src, 'rb').read(); jl = struct.unpack_from('<I', d, 12)[0]; j = json.loads(d[20:20+jl])
    b0 = 20 + jl + 8; BIN = d[b0:b0 + struct.unpack_from('<I', d, 20+jl)[0]]
    def acc(i):
        a = j['accessors'][i]; v = j['bufferViews'][a['bufferView']]; dt = CT[a['componentType']]; n = NC[a['type']]
        off = v.get('byteOffset', 0) + a.get('byteOffset', 0); stride = v.get('byteStride', 0); isz = np.dtype(dt).itemsize * n
        if stride and stride != isz:
            raw = np.frombuffer(BIN, np.uint8, a['count'] * stride, off).reshape(-1, stride)[:, :isz].copy()
            arr = raw.view(dt).reshape(a['count'], n)
        else: arr = np.frombuffer(BIN, dt, a['count'] * n, off).reshape(a['count'], n).copy()
        if a.get('normalized') and dt != np.float32: arr = arr.astype(np.float32) / np.iinfo(dt).max
        return arr
    nodes = j['nodes']; parent = {}
    for i, n in enumerate(nodes):
        for c in n.get('children', []): parent[c] = i
    world = {}
    def W(i):
        if i not in world: world[i] = (W(parent[i]) if i in parent else np.eye(4)) @ node_local(nodes[i])
        return world[i]
    hb = j['extensions']['VRMC_vrm']['humanoid']['humanBones']
    keep = [k for k in KEEP if k in hb]; knode = {hb[k]['node']: k for k in keep}
    kidx = {k: i for i, k in enumerate(keep)}
    def keep_of(nd):
        while nd is not None:
            if nd in knode: return kidx[knode[nd]]
            nd = parent.get(nd)
        return kidx['hips']
    # 새 뼈대 (월드 기본 자세에서 로컬 다시 계산)
    def kparent(k):
        nd = parent.get(hb[k]['node'])
        while nd is not None and nd not in knode: nd = parent.get(nd)
        return kidx[knode[nd]] if nd is not None else -1
    jw = [W(hb[k]['node']) for k in keep]
    jout = []
    for i, k in enumerate(keep):
        p = kparent(k); L = (np.linalg.inv(jw[p]) @ jw[i]) if p >= 0 else jw[i]
        R = L[:3, :3]; R = R / np.linalg.norm(R, axis=0)
        jout.append({'name': k, 'parent': p, 't': L[:3, 3].tolist(), 'r': m_to_quat(R).tolist()})
    ibm = np.stack([np.linalg.inv(m).T.ravel() for m in jw]).astype(np.float32)
    # 이미지 (머티리얼이 쓰는 baseColor 만)
    out_bin = bytearray(); views = []; accs = []
    def add_view(b, target=None):
        while len(out_bin) % 4: out_bin.append(0)
        v = {'buffer': 0, 'byteOffset': len(out_bin), 'byteLength': len(b)}
        if target: v['target'] = target
        out_bin.extend(b); views.append(v); return len(views) - 1
    def add_acc(arr, ctype, typ, target=None, minmax=False):
        a = {'bufferView': add_view(np.ascontiguousarray(arr).tobytes(), target), 'componentType': ctype, 'count': int(arr.shape[0]), 'type': typ}
        if minmax: a['min'] = arr.min(0).tolist(); a['max'] = arr.max(0).tolist()
        accs.append(a); return len(accs) - 1
    img_map = {}; images = []; textures = []
    def tex_of(ti):
        src_img = j['textures'][ti]['source']
        if src_img in img_map: return img_map[src_img]
        im = j['images'][src_img]; v = j['bufferViews'][im['bufferView']]
        I = Image.open(io.BytesIO(BIN[v.get('byteOffset', 0):v.get('byteOffset', 0) + v['byteLength']])).convert('RGBA')
        if max(I.size) > maxtex: I.thumbnail((maxtex, maxtex), Image.LANCZOS)
        alpha = np.asarray(I)[:, :, 3].min() < 250
        buf = io.BytesIO()
        if alpha: I.save(buf, 'PNG', optimize=True); mime = 'image/png'
        else: I.convert('RGB').save(buf, 'JPEG', quality=88); mime = 'image/jpeg'
        images.append({'name': im.get('name', ''), 'mimeType': mime, 'bufferView': add_view(buf.getvalue())})
        textures.append({'source': len(images) - 1, 'sampler': 0}); img_map[src_img] = len(textures) - 1
        return img_map[src_img]
    mats = []
    for m in j['materials']:
        pbr = m.get('pbrMetallicRoughness', {}); mt = m.get('extensions', {}).get('VRMC_materials_mtoon', {})
        nm = {'name': m['name'], 'pbrMetallicRoughness': {'baseColorFactor': pbr.get('baseColorFactor', [1, 1, 1, 1]), 'metallicFactor': 0, 'roughnessFactor': 1},
              'alphaMode': m.get('alphaMode', 'OPAQUE'), 'doubleSided': m.get('doubleSided', False), 'extras': {'shade': mt.get('shadeColorFactor', [0.75, 0.7, 0.75])}}
        if m.get('alphaMode') == 'MASK': nm['alphaCutoff'] = m.get('alphaCutoff', 0.5)
        if 'baseColorTexture' in pbr: nm['pbrMetallicRoughness']['baseColorTexture'] = {'index': tex_of(pbr['baseColorTexture']['index'])}
        mats.append(nm)
    prims = []; stats = 0
    for n in nodes:
        if 'mesh' not in n: continue
        skin = j['skins'][n['skin']]; jmap = np.array([keep_of(x) for x in skin['joints']])
        for p in j['meshes'][n['mesh']]['primitives']:
            A = p['attributes']; idx = acc(p['indices']).ravel()
            used, inv = np.unique(idx, return_inverse=True)
            P = acc(A['POSITION'])[used].astype(np.float32); Nn = acc(A['NORMAL'])[used].astype(np.float32)
            UV = acc(A['TEXCOORD_0'])[used].astype(np.float32) if 'TEXCOORD_0' in A else np.zeros((len(used), 2), np.float32)
            Jt = acc(A['JOINTS_0'])[used].astype(np.int64); Wt = acc(A['WEIGHTS_0'])[used].astype(np.float32)
            # 합친 뼈 기준으로 가중치 합산 → 상위 4개
            K = len(keep); WW = np.zeros((len(used), K), np.float32)
            for c in range(4): np.add.at(WW, (np.arange(len(used)), jmap[Jt[:, c]]), Wt[:, c])
            top = np.argsort(-WW, 1)[:, :4]; tw = np.take_along_axis(WW, top, 1); tw /= np.maximum(tw.sum(1, keepdims=True), 1e-8)
            I16 = inv.astype(np.uint16 if len(used) < 65536 else np.uint32)
            prims.append({'attributes': {'POSITION': add_acc(P, 5126, 'VEC3', 34962, True), 'NORMAL': add_acc(Nn, 5126, 'VEC3', 34962),
                                         'TEXCOORD_0': add_acc(UV, 5126, 'VEC2', 34962), 'JOINTS_0': add_acc(top.astype(np.uint8), 5121, 'VEC4', 34962),
                                         'WEIGHTS_0': add_acc(tw.astype(np.float32), 5126, 'VEC4', 34962)},
                          'indices': add_acc(I16.reshape(-1, 1), 5123 if I16.dtype == np.uint16 else 5125, 'SCALAR', 34963), 'material': p['material']})
            stats += len(used)
    # 노드: 0 = 모델 루트, 1.. = 뼈, 마지막 = 메시
    gnodes = [{'name': 'XF_Model', 'children': []}]
    for i, jo in enumerate(jout):
        gnodes.append({'name': jo['name'], 'translation': jo['t'], 'rotation': jo['r'], 'children': []})
    for i, jo in enumerate(jout):
        (gnodes[jo['parent'] + 1]['children'] if jo['parent'] >= 0 else gnodes[0]['children']).append(i + 1)
    mesh_node = len(gnodes); gnodes.append({'name': 'XF_Body', 'mesh': 0, 'skin': 0}); gnodes[0]['children'].append(mesh_node)
    for g in gnodes:
        if not g.get('children'): g.pop('children', None)
    ibm_acc = add_acc(ibm, 5126, 'MAT4')
    meta = j['extensions']['VRMC_vrm'].get('meta', {})
    G = {'asset': {'version': '2.0', 'generator': 'XF vrm2web', 'copyright': ', '.join(meta.get('authors', []))},
         'extras': {'xf_humanoid': keep, 'source': src.split('/')[-1], 'vrm_meta': {k: meta.get(k) for k in ('name', 'authors', 'licenseUrl', 'avatarPermission', 'commercialUsage') if k in meta}},
         'scene': 0, 'scenes': [{'nodes': [0]}], 'nodes': gnodes, 'meshes': [{'name': 'XF_Body', 'primitives': prims}],
         'skins': [{'joints': list(range(1, len(jout) + 1)), 'inverseBindMatrices': ibm_acc, 'skeleton': 1}],
         'materials': mats, 'textures': textures, 'images': images, 'samplers': [{'magFilter': 9729, 'minFilter': 9987, 'wrapS': 10497, 'wrapT': 10497}],
         'accessors': accs, 'bufferViews': views, 'buffers': [{'byteLength': len(out_bin)}]}
    js = json.dumps(G, ensure_ascii=False, separators=(',', ':')).encode('utf8'); js += b' ' * ((4 - len(js) % 4) % 4)
    while len(out_bin) % 4: out_bin.append(0)
    with open(dst, 'wb') as f:
        f.write(struct.pack('<III', 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(out_bin)))
        f.write(struct.pack('<II', len(js), 0x4E4F534A)); f.write(js)
        f.write(struct.pack('<II', len(out_bin), 0x004E4942)); f.write(out_bin)
    print(dst, 'joints', len(keep), 'verts', stats, 'prims', len(prims), 'size %.1f MB' % ((len(js) + len(out_bin)) / 1e6))

if __name__ == '__main__':
    convert(sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 1024)
