# 블렌더 머티리얼(JSON) → 유니티 셰이더(.shader) + 머티리얼/애니메이션 데이터(JSON) + 미리보기
import json, re, os, sys, math

MATJSON = sys.argv[2] if len(sys.argv) > 2 else 'materials.json'
D = json.load(open(MATJSON, encoding='utf-8'))
FPS = float(D.get('fps', 24.0)); FRAME0 = float(D.get('frameStart', 1.0))
OUT = sys.argv[1] if len(sys.argv) > 1 else 'unity'

COLOR_OUT = {('ShaderNodeValToRGB', 'Color'), ('ShaderNodeTexNoise', 'Color'), ('ShaderNodeTexVoronoi', 'Color'), ('ShaderNodeTexGradient', 'Color'),
             ('ShaderNodeTexWave', 'Color'), ('ShaderNodeMix', 'Result_Color'), ('ShaderNodeHueSaturation', 'Color'), ('ShaderNodeInvert', 'Color'),
             ('ShaderNodeTexImage', 'Color'), ('ShaderNodeRGB', 'Color')}

def lit(x):
    x = float(x)
    if not math.isfinite(x): x = 0.0
    s = repr(round(x, 6))
    return '(' + s + ')' if x < 0 else s
def lit3(v): return 'float3(%s, %s, %s)' % (lit(v[0]), lit(v[1]), lit(v[2]))

class Gen:
    def __init__(s, mat):
        s.m = mat; s.lines = []; s.memo = {}; s.n = 0; s.props = []; s.prop_of = {}; s.textures = []; s.notes = set()
        s.anim = {}   # (node, kind, idx) -> {component: curve}
        for c in mat.get('anim', []):
            mm = re.match(r'nodes\["(.+?)"\]\.(inputs|outputs)\[(\d+)\]\.default_value', c['path'])
            if mm: s.anim.setdefault((mm.group(1), mm.group(2), int(mm.group(3))), {})[c['index']] = c; continue
            mm = re.match(r'nodes\["(.+?)"\]\.color_ramp\.elements\[(\d+)\]\.position', c['path'])
            if mm: s.anim.setdefault((mm.group(1), 'ramp', int(mm.group(2))), {})[0] = c; continue
            mm = re.match(r'nodes\["(.+?)"\]\.color_ramp\.elements\[(\d+)\]\.color', c['path'])
            if mm: s.anim.setdefault((mm.group(1), 'rampc', int(mm.group(2))), {})[c['index']] = c; continue
            s.notes.add('지원하지 않는 애니메이션: ' + c['path'])
    def var(s, typ, expr):
        s.n += 1; v = 'v%d' % s.n; s.lines.append('%s %s = %s;' % (typ, v, expr)); return v
    # 애니메이션되는 값 → 머티리얼 속성
    def prop(s, key, label, default, is_vec):
        if key in s.prop_of: return s.prop_of[key]
        name = '_A%d' % len(s.props)
        curves = s.anim.get(key, {})
        s.props.append({'name': name, 'label': label, 'default': default, 'vec': is_vec, 'curves': curves})
        ref = 'xf_v3(%s)' % name if is_vec else name
        s.prop_of[key] = ref; return ref

    def tree_ctx(s, tree, outer=None):
        nodes = {n['name']: n for n in tree['nodes']}
        links = {}
        for l in tree['links']:
            if len(l) > 4 and not (l[4] & 2): continue        # 무효 링크 무시
            links[(l[2], l[3])] = (l[0], l[1])
        return {'nodes': nodes, 'links': links, 'outer': outer, 'id': id(tree), 'top': outer is None}

    # 입력값: 연결 → 식, 아니면 기본값(애니메이션이면 속성)
    def inp(s, ctx, node, ident, want):
        src = ctx['links'].get((node['name'], ident))
        if src:
            e, t = s.out(ctx, src[0], src[1])
            return s.conv(e, t, want)
        keys = list(node['in'].keys()); idx = keys.index(ident) if ident in keys else -1
        val = node['in'].get(ident)
        if ctx['top'] and (node['name'], 'inputs', idx) in s.anim:
            isv = isinstance(val, list)
            e = s.prop((node['name'], 'inputs', idx), '%s · %s' % (node['name'], ident), val, isv)
            return s.conv(e, 'v' if isv else 'f', want)
        if val is None: val = 0.0
        if isinstance(val, list):
            e = lit3(val); return s.conv(e, 'c' if len(val) == 4 and ident.lower().find('color') >= 0 or ident in ('Color', 'Base Color', 'Emission Color', 'A_Color', 'B_Color') else 'v', want)
        if isinstance(val, str): val = 0.0
        return s.conv(lit(val), 'f', want)
    def conv(s, e, t, want):
        if want == t or (want in 'vc' and t in 'vc'): return e
        if want == 'S':
            if t == 'S': return e
            return 'xfc(%s, 1.0)' % (e if t in 'vc' else 'xf_f3(%s)' % e)
        if t == 'S': s.notes.add('셰이더 출력이 값 입력에 연결됨(0으로 처리)'); return '0.0' if want == 'f' else 'float3(0, 0, 0)'
        if want == 'f': return ('xf_gray(%s)' if t == 'c' else 'xf_avg(%s)') % e
        return 'xf_f3(%s)' % e

    def out(s, ctx, nname, sock):
        key = (ctx['id'], nname, sock)
        if key in s.memo: return s.memo[key]
        node = ctx['nodes'].get(nname)
        r = s.build(ctx, node, sock) if node else ('0.0', 'f')
        s.memo[key] = r; return r

    def build(s, ctx, n, sock):
        k = n['idname']; I = lambda ident, want: s.inp(ctx, n, ident, want)
        c1 = n.get('custom1', 0); c2 = n.get('custom2', 0); P = n.get('props', {})
        if k == 'NodeReroute':
            src = ctx['links'].get((n['name'], 'Input'))
            if not src: return ('0.0', 'f')
            return s.out(ctx, src[0], src[1])
        if k == 'ShaderNodeTexCoord':
            m = {'UV': 'IN_UV', 'Object': 'IN_OBJ', 'Generated': 'IN_GEN', 'Normal': 'IN_NRM'}
            if sock not in m: s.notes.add('Texture Coordinate 의 %s 출력은 UV 로 대체' % sock)
            return (m.get(sock, 'IN_UV'), 'v')
        if k == 'ShaderNodeMapping':
            vec = I('Vector', 'v') if (n['name'], 'Vector') in ctx['links'] else 'float3(0, 0, 0)'
            return (s.var('float3', 'xf_mapping(%s, %s, %s, %s, %s)' % (vec, I('Location', 'v'), I('Rotation', 'v'), I('Scale', 'v'), lit(c1))), 'v')
        def texvec(img=False):
            if (n['name'], 'Vector') in ctx['links']: return I('Vector', 'v')
            return 'IN_UV' if img else 'IN_GEN'
        if k == 'ShaderNodeTexNoise':
            dims = P.get('dimensions', 3)
            if dims not in (3, 4): s.notes.add('%dD 노이즈는 3D 로 계산' % dims)
            if P.get('type', 1) != 1: s.notes.add('노이즈 종류 %s 는 fBM 으로 근사' % P.get('type'))
            w = I('W', 'f') if dims == 4 else '0.0'
            args = '%s, %s, %s, %s, %s, %s, %s, %s' % (texvec(), w, I('Scale', 'f'), I('Detail', 'f'), I('Roughness', 'f'), I('Lacunarity', 'f'), I('Distortion', 'f'), lit(P.get('normalize', 1)))
            if sock == 'Color': return (s.var('float3', 'xf_noise_col(%s)' % args), 'c')
            return (s.var('float', 'xf_noise(%s)' % args), 'f')
        if k == 'ShaderNodeTexVoronoi':
            feat = P.get('feature', 0); metric = P.get('distance', 0)
            if P.get('dimensions', 3) != 3: s.notes.add('보로노이 %dD 는 3D 로 계산' % P.get('dimensions'))
            if I('Detail', 'f') not in ('0.0',): s.notes.add('보로노이 Detail(프랙탈)은 1단계로 계산')
            co, sc, rnd, ex = texvec(), I('Scale', 'f'), I('Randomness', 'f'), I('Exponent', 'f')
            suf = {'Distance': ('dist', 'float', 'f'), 'Color': ('col', 'float3', 'c'), 'Position': ('pos', 'float3', 'v')}.get(sock, ('dist', 'float', 'f'))
            if feat == 2:
                return (s.var(suf[1], 'xf_vors_%s(%s, %s, %s, %s, %s, %s)' % (suf[0], co, sc, I('Smoothness', 'f'), rnd, lit(metric), ex)), suf[2])
            if feat != 0: s.notes.add('보로노이 기능 %s 는 F1 로 근사' % feat)
            return (s.var(suf[1], 'xf_vor_%s(%s, %s, %s, %s, %s)' % (suf[0], co, sc, rnd, lit(metric), ex)), suf[2])
        if k == 'ShaderNodeTexGradient':
            f = s.var('float', 'saturate(xf_gradient(%s, %s))' % (texvec(), lit(P.get('gradient_type', 0))))
            return (f, 'f') if sock == 'Fac' else ('xf_f3(%s)' % f, 'c')
        if k == 'ShaderNodeTexWave':
            f = s.var('float', 'xf_wave(%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)' % (texvec(), I('Scale', 'f'), I('Distortion', 'f'), I('Detail', 'f'), I('Detail Scale', 'f'),
                      I('Detail Roughness', 'f'), I('Phase Offset', 'f'), lit(P.get('wave_type', 0)), lit(P.get('bands_direction', 0)), lit(P.get('wave_profile', 0))))
            return (f, 'f') if sock == 'Fac' else ('xf_f3(%s)' % f, 'c')
        if k == 'ShaderNodeTexImage':
            name = '_T%d' % len(s.textures); s.textures.append({'name': name, 'image': n.get('image', '?')})
            v = s.var('float4', 'tex2D(%s, %s.xy)' % (name, texvec(True)))
            return ('%s.xyz' % v, 'c') if sock == 'Color' else ('%s.w' % v, 'f')
        if k == 'ShaderNodeValToRGB':
            ramp = n.get('ramp') or [[0, 0, 0, 0, 1], [1, 1, 1, 1, 1]]
            mode = n.get('interp', 0)
            if mode in (2, 3): s.notes.add('컬러 램프 B-스플라인/카디널 보간은 부드러운 곡선으로 근사')
            fac = s.var('float', I('Fac', 'f'))
            pos = []
            for i, e in enumerate(ramp):
                if ctx['top'] and (n['name'], 'ramp', i) in s.anim: pos.append(s.prop((n['name'], 'ramp', i), '%s · 지점 %d 위치' % (n['name'], i), e[0], False))
                else: pos.append(lit(e[0]))
            if sock == 'Alpha':
                cur = lit(ramp[0][4])
                for i in range(len(ramp) - 1):
                    cur = s.var('float', 'xf_ramp1(%s, %s, %s, %s, %s, %s, %s)' % (cur, fac, pos[i], pos[i + 1], lit(ramp[i][4]), lit(ramp[i + 1][4]), lit(mode)))
                return (cur, 'f')
            cur = lit3(ramp[0][1:4])
            for i in range(len(ramp) - 1):
                cur = s.var('float3', 'xf_ramp3(%s, %s, %s, %s, %s, %s, %s)' % (cur, fac, pos[i], pos[i + 1], lit3(ramp[i][1:4]), lit3(ramp[i + 1][1:4]), lit(mode)))
            return (cur, 'c')
        if k == 'ShaderNodeMath':
            e = 'xf_math(%s, %s, %s, %s)' % (lit(c1), I('Value', 'f'), I('Value_001', 'f'), I('Value_002', 'f'))
            if c2 & 1: e = 'saturate(%s)' % e
            return (s.var('float', e), 'f')
        if k == 'ShaderNodeVectorMath':
            if c1 in (7, 8, 9) or sock == 'Value':
                return (s.var('float', 'xf_vmathf(%s, %s, %s)' % (lit(c1), I('Vector', 'v'), I('Vector_001', 'v'))), 'f')
            return (s.var('float3', 'xf_vmath(%s, %s, %s, %s, %s)' % (lit(c1), I('Vector', 'v'), I('Vector_001', 'v'), I('Vector_002', 'v'), I('Scale', 'f'))), 'v')
        if k == 'ShaderNodeMix':
            dt = P.get('data_type', 0); cf = P.get('clamp_factor', 1)
            if dt == 0:
                f = I('Factor_Float', 'f'); f = 'saturate(%s)' % f if cf else f
                return (s.var('float', 'lerp(%s, %s, %s)' % (I('A_Float', 'f'), I('B_Float', 'f'), f)), 'f')
            if dt == 1:
                f = I('Factor_Float', 'f'); f = 'saturate(%s)' % f if cf else f
                return (s.var('float3', 'lerp(%s, %s, %s)' % (I('A_Vector', 'v'), I('B_Vector', 'v'), f)), 'v')
            f = I('Factor_Float', 'f'); f = 'saturate(%s)' % f if cf else f
            bt = P.get('blend_type', 0)
            if bt not in (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 16, 17, 18): s.notes.add('색 섞기 모드 %d 는 Mix 로 근사' % bt)
            e = 'xf_mix_rgb(%s, %s, %s, %s)' % (lit(bt), f, I('A_Color', 'c'), I('B_Color', 'c'))
            if P.get('clamp_result'): e = 'saturate(%s)' % e
            return (s.var('float3', e), 'c')
        if k == 'ShaderNodeHueSaturation':
            return (s.var('float3', 'xf_huesat(%s, %s, %s, %s, %s)' % (I('Hue', 'f'), I('Saturation', 'f'), I('Value', 'f'), I('Fac', 'f'), I('Color', 'c'))), 'c')
        if k == 'ShaderNodeInvert':
            return (s.var('float3', 'xf_invert(%s, %s)' % (I('Fac', 'f'), I('Color', 'c'))), 'c')
        if k == 'ShaderNodeMapRange':
            if P.get('data_type', 10) != 10 or P.get('interpolation_type', 0) != 0: s.notes.add('Map Range 는 실수·선형으로 계산')
            return (s.var('float', 'xf_maprange(%s, %s, %s, %s, %s, %s)' % (I('Value', 'f'), I('From Min', 'f'), I('From Max', 'f'), I('To Min', 'f'), I('To Max', 'f'), lit(P.get('clamp', 1)))), 'f')
        if k == 'ShaderNodeLayerWeight':
            fn = 'xf_layer_fresnel' if sock == 'Fresnel' else 'xf_layer_facing'
            return (s.var('float', '%s(%s, NDV)' % (fn, I('Blend', 'f'))), 'f')
        if k == 'ShaderNodeCombineXYZ':
            return (s.var('float3', 'float3(%s, %s, %s)' % (I('X', 'f'), I('Y', 'f'), I('Z', 'f'))), 'v')
        if k == 'ShaderNodeSeparateXYZ':
            v = s.var('float3', I('Vector', 'v')); return ('%s.%s' % (v, sock.lower()), 'f')
        if k == 'ShaderNodeValue':
            val = (n.get('outval') or {}).get('Value', 0.0) or 0.0
            if ctx['top'] and (n['name'], 'outputs', 0) in s.anim: return (s.prop((n['name'], 'outputs', 0), n['name'], val, False), 'f')
            return (lit(val), 'f')
        if k == 'ShaderNodeRGB':
            val = (n.get('outval') or {}).get('Color', [1, 1, 1, 1]); return (lit3(val), 'c')
        if k == 'ShaderNodeEmission':
            return (s.var('XFC', 'xfc(%s * %s, 1.0)' % (I('Color', 'c'), I('Strength', 'f'))), 'S')
        if k == 'ShaderNodeBsdfTransparent':
            return ('xfc(float3(0, 0, 0), 0.0)', 'S')
        if k == 'ShaderNodeMixShader':
            return (s.var('XFC', 'xfc_mix(%s, %s, %s)' % (I('Fac', 'f'), I('Shader', 'S'), I('Shader_001', 'S'))), 'S')
        if k == 'ShaderNodeAddShader':
            return (s.var('XFC', 'xfc_add(%s, %s)' % (I('Shader', 'S'), I('Shader_001', 'S'))), 'S')
        if k == 'ShaderNodeBsdfPrincipled':
            s.notes.add('Principled BSDF 는 조명 없는 발광 이펙트로 근사')
            return (s.var('XFC', 'xfc_principled(%s, %s, %s, %s)' % (I('Base Color', 'c'), I('Alpha', 'f'), I('Emission Color', 'c'), I('Emission Strength', 'f'))), 'S')
        if k == 'ShaderNodeGroup':
            g = n.get('group')
            if not g: s.notes.add('노드 그룹을 읽지 못함'); return ('0.0', 'f')
            gctx = s.tree_ctx(g, (ctx, n))
            go = [x for x in g['nodes'] if x['idname'] == 'NodeGroupOutput']
            src = gctx['links'].get((go[0]['name'], sock)) if go else None
            if not src: return ('0.0', 'f')
            return s.out(gctx, src[0], src[1])
        if k == 'NodeGroupInput':
            octx, onode = ctx['outer']
            src = octx['links'].get((onode['name'], sock))
            if src: return s.out(octx, src[0], src[1])
            val = onode['in'].get(sock, 0.0)
            return (lit3(val), 'v') if isinstance(val, list) else (lit(val or 0), 'f')
        s.notes.add('지원하지 않는 노드: ' + k)
        return ('0.0', 'f')

    def run(s):
        ctx = s.tree_ctx(s.m['tree'])
        outs = [n for n in s.m['tree']['nodes'] if n['idname'] == 'ShaderNodeOutputMaterial']
        outs.sort(key=lambda n: 0 if n['flag'] & 64 else 1)     # NODE_DO_OUTPUT 우선
        res = 'xfc(float3(0, 0, 0), 0.0)'
        if outs:
            src = ctx['links'].get((outs[0]['name'], 'Surface'))
            if src:
                e, t = s.out(ctx, src[0], src[1]); res = s.conv(e, t, 'S')
        s.lines.append('XFC RESULT = %s;' % res)
        return s

def safe(n): return re.sub(r'[^0-9A-Za-z_\-]', '_', n)

def shader_text(g, name, gen_loc, gen_size):
    props = []
    for p in g.props:
        if p['vec']:
            v = (p['default'] + [0, 0, 0, 0])[:4]
            props.append('        %s ("%s", Vector) = (%s, %s, %s, %s)' % (p['name'], p['label'].replace('"', "'"), v[0], v[1], v[2], 0))
        else:
            props.append('        %s ("%s", Float) = %s' % (p['name'], p['label'].replace('"', "'"), float(p['default'] or 0)))
    for t in g.textures: props.append('        %s ("이미지: %s", 2D) = "white" {}' % (t['name'], t['image'].replace('"', "'")))
    unis = ['        float4 %s;' % p['name'] if p['vec'] else '        float %s;' % p['name'] for p in g.props] + ['        sampler2D %s;' % t['name'] for t in g.textures]
    body = '\n'.join('                ' + l for l in g.lines)
    return '''// XF — 블렌더 머티리얼 "%(name)s" 에서 자동 변환 (xf_blend2unity)
// 이 파일은 다시 변환하면 덮어써집니다. 수치는 머티리얼 Inspector 에서 조정하세요.
Shader "XF/Blender/%(name)s"
{
    Properties
    {
        [Header(XF Blender FX)]
        _Intensity ("발광 세기 배율", Float) = 1
        [Toggle] _SoftClip ("밝은 부분 부드럽게 (블렌더 톤매핑 근사)", Float) = 1
        _Additive ("가산 혼합 (0 = 알파, 1 = 가산)", Range(0, 1)) = 0
        [Toggle] _ObjAxisFix ("Object 좌표를 블렌더 축으로 변환", Float) = 1
        _ObjScale ("Object 좌표 배율", Float) = 1
        _GenLoc ("Generated 좌표 중심 (블렌더 텍스처 공간)", Vector) = (%(gl0)s, %(gl1)s, %(gl2)s, 0)
        _GenSize ("Generated 좌표 반크기", Vector) = (%(gs0)s, %(gs1)s, %(gs2)s, 0)
        [Header(Blender Animated Values)]
%(props)s
    }
    SubShader
    {
        Tags { "Queue" = "Transparent" "RenderType" = "Transparent" "IgnoreProjector" = "True" "PreviewType" = "Plane" }
        Blend One OneMinusSrcAlpha
        ZWrite Off
        Cull Off
        Pass
        {
            CGPROGRAM
            #pragma vertex vert
            #pragma fragment frag
            #pragma target 3.5
            #include "UnityCG.cginc"
            #include "XF_BlenderNodes.hlsl"

            float _Intensity, _SoftClip, _Additive, _ObjAxisFix, _ObjScale;
            float4 _GenLoc, _GenSize;
%(unis)s

            struct v2f { float4 pos : SV_POSITION; float2 uv : TEXCOORD0; float3 opos : TEXCOORD1; float3 wn : TEXCOORD2; float3 wp : TEXCOORD3; float3 onrm : TEXCOORD4; };
            v2f vert(appdata_full v)
            {
                v2f o;
                o.pos = UnityObjectToClipPos(v.vertex);
                o.uv = v.texcoord.xy;
                o.opos = v.vertex.xyz;
                o.onrm = v.normal;
                o.wn = UnityObjectToWorldNormal(v.normal);
                o.wp = mul(unity_ObjectToWorld, v.vertex).xyz;
                return o;
            }
            float4 frag(v2f i, float face : VFACE) : SV_Target
            {
                float3 IN_UV = float3(i.uv, 0.0);
                float3 bo = i.opos; float3 bn = i.onrm;
                if (_ObjAxisFix > 0.5) { bo = float3(-bo.x, -bo.z, bo.y); bn = float3(-bn.x, -bn.z, bn.y); }
                bo *= _ObjScale;
                float3 IN_OBJ = bo;
                float3 IN_NRM = normalize(bn);
                float3 IN_GEN = (bo - (_GenLoc.xyz - _GenSize.xyz)) / max(2.0 * _GenSize.xyz, 1e-6);
                float3 N = normalize(i.wn) * (face > 0 ? 1.0 : -1.0);
                float3 V = normalize(_WorldSpaceCameraPos - i.wp);
                float NDV = dot(N, V);

%(body)s

                float3 col = RESULT.e * _Intensity;
                if (_SoftClip > 0.5) col = 1.0 - exp(-max(col, 0.0));
                return float4(col, saturate(RESULT.a) * (1.0 - _Additive));
            }
            ENDCG
        }
    }
    Fallback Off
}
''' % {'name': name, 'props': '\n'.join(props), 'unis': '\n'.join(unis), 'body': body,
       'gl0': gen_loc[0], 'gl1': gen_loc[1], 'gl2': gen_loc[2], 'gs0': gen_size[0], 'gs1': gen_size[1], 'gs2': gen_size[2]}

# ── 애니메이션 키 → 유니티 키 (시간 초, 값, 접선, 가중치)
def unity_keys(keys):
    out = []
    for i, k in enumerate(keys):
        t, v, lt, lv, rt, rv, ipo = k
        prev = keys[i - 1] if i > 0 else None; nxt = keys[i + 1] if i + 1 < len(keys) else None
        T = (t - FRAME0) / FPS
        # 들어오는 쪽: 이전 키의 보간 방식
        if prev is None: ins, inw = 0.0, 1 / 3
        elif prev[6] == 0: ins, inw = float('inf'), 1 / 3
        elif prev[6] == 1: ins, inw = (v - prev[1]) / ((t - prev[0]) / FPS), 1 / 3
        else:
            dt = t - lt; ins = (v - lv) / (dt / FPS) if dt > 1e-6 else 0.0; inw = min(1, max(0.01, dt / max(t - prev[0], 1e-6)))
        if nxt is None: outs, outw = 0.0, 1 / 3
        elif ipo == 0: outs, outw = float('inf'), 1 / 3
        elif ipo == 1: outs, outw = (nxt[1] - v) / ((nxt[0] - t) / FPS), 1 / 3
        else:
            dt = rt - t; outs = (rv - v) / (dt / FPS) if dt > 1e-6 else 0.0; outw = min(1, max(0.01, dt / max(nxt[0] - t, 1e-6)))
        out.append({'t': round(T, 5), 'v': v, 'inS': ins if math.isfinite(ins) else 1e30, 'outS': outs if math.isfinite(outs) else 1e30, 'inW': inw, 'outW': outw})
    return out

if __name__ == '__main__':
    os.makedirs(OUT + '/Shaders', exist_ok=True)
    gens = {}; manifest = {'fps': FPS, 'frameStart': FRAME0, 'materials': []}
    texspace = D.get('texspace', {})
    used_names = set()
    for m in D['materials']:
        g = Gen(m).run(); gens[m['name']] = g
        fname = safe(m['name'])
        while fname in used_names: fname += '_'
        used_names.add(fname)
        ts = texspace.get(m['name'], {'loc': [0, 0, 0], 'size': [1, 1, 1]})
        open('%s/Shaders/XF_%s.shader' % (OUT, fname), 'w', encoding='utf-8').write(shader_text(g, m['name'], ts['loc'], ts['size']))
        curves = []
        for p in g.props:
            for comp, c in sorted(p['curves'].items()):
                prop = 'material.%s' % p['name'] + ('.%s' % 'xyzw'[comp] if p['vec'] else '')
                curves.append({'prop': prop, 'keys': unity_keys(c['keys'])})
        manifest['materials'].append({'name': m['name'], 'file': fname, 'shader': 'XF/Blender/' + m['name'], 'curves': curves,
                                      'textures': [{'prop': t['name'], 'image': t['image']} for t in g.textures], 'notes': sorted(g.notes)})
    json.dump(manifest, open(OUT + '/xf_blender_fx.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    import pickle; pickle.dump({k: (v.lines, v.props, v.textures) for k, v in gens.items()}, open(os.path.join(OUT, '..', 'gens.pkl') if False else 'gens.pkl', 'wb'))
    allnotes = {}
    for mm in manifest['materials']:
        for n in mm['notes']: allnotes[n] = allnotes.get(n, 0) + 1
    print(len(manifest['materials']), 'shaders;', sum(len(x['curves']) for x in manifest['materials']), 'curves')
    for k, v in sorted(allnotes.items(), key=lambda x: -x[1]): print(' ', v, k)
