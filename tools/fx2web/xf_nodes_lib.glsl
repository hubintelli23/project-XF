

// ───────── 셰이더(클로저): e = 발광(이미 가림 정도가 곱해짐), a = 불투명도
struct XFC { float3 e; float a; };
XFC xfc(float3 e, float a) { XFC c; c.e = e; c.a = a; return c; }
XFC xfc_mix(float f, XFC A, XFC B) { f = saturate(f); return xfc(lerp(A.e, B.e, f), lerp(A.a, B.a, f)); }
XFC xfc_add(XFC A, XFC B) { return xfc(A.e + B.e, saturate(A.a + B.a)); }
XFC xfc_principled(float3 baseCol, float alpha, float3 emisCol, float emisStrength)
{   // 이펙트용 근사: 조명 없이 기본색 일부 + 발광
    alpha = saturate(alpha);
    return xfc((baseCol * 0.35 + emisCol * emisStrength) * alpha, alpha);
}

// ───────── 형 변환
float  xf_gray(float3 c) { return dot(c, float3(0.2126729, 0.7151522, 0.0721750)); }
float  xf_avg(float3 v)  { return (v.x + v.y + v.z) / 3.0; }
float3 xf_f3(float f)    { return float3(f, f, f); }
float3 xf_v3(float4 v)   { return v.xyz; }

// ───────── 해시 (Bob Jenkins lookup3 — 블렌더와 동일)
uint xf_rot(uint x, uint k) { return (x << k) | (x >> (32u - k)); }
void xf_final(inout uint a, inout uint b, inout uint c)
{
    c ^= b; c -= xf_rot(b, 14u); a ^= c; a -= xf_rot(c, 11u); b ^= a; b -= xf_rot(a, 25u);
    c ^= b; c -= xf_rot(b, 16u); a ^= c; a -= xf_rot(c, 4u);  b ^= a; b -= xf_rot(a, 14u);
    c ^= b; c -= xf_rot(b, 24u);
}
void xf_mixh(inout uint a, inout uint b, inout uint c)
{
    a -= c; a ^= xf_rot(c, 4u);  c += b; b -= a; b ^= xf_rot(a, 6u);  a += c;
    c -= b; c ^= xf_rot(b, 8u);  b += a; a -= c; a ^= xf_rot(c, 16u); c += b;
    b -= a; b ^= xf_rot(a, 19u); a += c; c -= b; c ^= xf_rot(b, 4u);  b += a;
}
uint xf_hash2(uint kx, uint ky) { uint a, b, c; a = b = c = 0xdeadbeefu + (2u << 2u) + 13u; b += ky; a += kx; xf_final(a, b, c); return c; }
uint xf_hash3(uint kx, uint ky, uint kz) { uint a, b, c; a = b = c = 0xdeadbeefu + (3u << 2u) + 13u; c += kz; b += ky; a += kx; xf_final(a, b, c); return c; }
uint xf_hash4(uint kx, uint ky, uint kz, uint kw) { uint a, b, c; a = b = c = 0xdeadbeefu + (4u << 2u) + 13u; a += kx; b += ky; c += kz; xf_mixh(a, b, c); a += kw; xf_final(a, b, c); return c; }
float xf_hf2(float x, float y) { return float(xf_hash2(asuint(x), asuint(y))) / 4294967295.0; }
float xf_hf3(float3 k) { return float(xf_hash3(asuint(k.x), asuint(k.y), asuint(k.z))) / 4294967295.0; }
float xf_hf4(float3 k, float w) { return float(xf_hash4(asuint(k.x), asuint(k.y), asuint(k.z), asuint(w))) / 4294967295.0; }
float3 xf_hf3to3(float3 k) { return float3(xf_hf3(k), xf_hf4(k, 1.0), xf_hf4(k, 2.0)); }
float3 xf_rand_off3(float seed) { return float3(100.0 + xf_hf2(seed, 0.0) * 100.0, 100.0 + xf_hf2(seed, 1.0) * 100.0, 100.0 + xf_hf2(seed, 2.0) * 100.0); }

// ───────── Perlin 노이즈 (블렌더 perlin_3d)
float xf_fade(float t) { return t * t * t * (t * (t * 6.0 - 15.0) + 10.0); }
float xf_negif(float v, uint c) { return c != 0u ? -v : v; }
float xf_grad3(uint h, float x, float y, float z)
{
    h = h & 15u;
    float u = h < 8u ? x : y;
    float vt = (h == 12u || h == 14u) ? x : z;
    float v = h < 4u ? y : vt;
    return xf_negif(u, h & 1u) + xf_negif(v, h & 2u);
}
float xf_perlin3(float3 p)
{
    float3 fl = floor(p); float3 f = p - fl;
    int3 i = int3(fl);
    uint X = uint(i.x), Y = uint(i.y), Z = uint(i.z);
    float u = xf_fade(f.x), v = xf_fade(f.y), w = xf_fade(f.z);
    float n000 = xf_grad3(xf_hash3(X, Y, Z), f.x, f.y, f.z);
    float n100 = xf_grad3(xf_hash3(X + 1u, Y, Z), f.x - 1.0, f.y, f.z);
    float n010 = xf_grad3(xf_hash3(X, Y + 1u, Z), f.x, f.y - 1.0, f.z);
    float n110 = xf_grad3(xf_hash3(X + 1u, Y + 1u, Z), f.x - 1.0, f.y - 1.0, f.z);
    float n001 = xf_grad3(xf_hash3(X, Y, Z + 1u), f.x, f.y, f.z - 1.0);
    float n101 = xf_grad3(xf_hash3(X + 1u, Y, Z + 1u), f.x - 1.0, f.y, f.z - 1.0);
    float n011 = xf_grad3(xf_hash3(X, Y + 1u, Z + 1u), f.x, f.y - 1.0, f.z - 1.0);
    float n111 = xf_grad3(xf_hash3(X + 1u, Y + 1u, Z + 1u), f.x - 1.0, f.y - 1.0, f.z - 1.0);
    float z0 = lerp(lerp(n000, n100, u), lerp(n010, n110, u), v);
    float z1 = lerp(lerp(n001, n101, u), lerp(n011, n111, u), v);
    return lerp(z0, z1, w);
}
float xf_snoise3(float3 p)
{
    // 블렌더는 아주 큰 좌표에서 정밀도 보정을 함 — 이펙트 범위에서는 영향 없음
    float r = xf_perlin3(p) * 0.9820;
    return (r == r) ? r : 0.0;
}
float xf_fbm3(float3 p, float detail, float rough, float lacun, float nrm)
{
    float fscale = 1.0, amp = 1.0, maxamp = 0.0, sum = 0.0;
    detail = clamp(detail, 0.0, 15.0);
    int n = int(detail);
    for (int i = 0; i <= n; i++)
    {
        float t = xf_snoise3(fscale * p);
        sum += t * amp; maxamp += amp; amp *= saturate(rough); fscale *= lacun;
    }
    float rmd = detail - floor(detail);
    if (rmd != 0.0)
    {
        float t = xf_snoise3(fscale * p);
        float sum2 = sum + t * amp;
        return nrm > 0.5 ? lerp(0.5 * sum / maxamp + 0.5, 0.5 * sum2 / (maxamp + amp) + 0.5, rmd) : lerp(sum, sum2, rmd);
    }
    return nrm > 0.5 ? 0.5 * sum / maxamp + 0.5 : sum;
}
float3 xf_noise_p(float3 co, float w, float scale, float distortion)
{
    float3 p = co * scale + float3(w, w, w) * 0.7071 * scale;   // 4D(W)는 3D 오프셋으로 근사
    if (distortion != 0.0)
        p += float3(xf_snoise3(p + xf_rand_off3(0.0)), xf_snoise3(p + xf_rand_off3(1.0)), xf_snoise3(p + xf_rand_off3(2.0))) * distortion;
    return p;
}
float xf_noise(float3 co, float w, float scale, float detail, float rough, float lacun, float distortion, float nrm)
{
    return xf_fbm3(xf_noise_p(co, w, scale, distortion), detail, rough, lacun, nrm);
}
float3 xf_noise_col(float3 co, float w, float scale, float detail, float rough, float lacun, float distortion, float nrm)
{
    float3 p = xf_noise_p(co, w, scale, distortion);
    return float3(xf_fbm3(p, detail, rough, lacun, nrm),
                  xf_fbm3(p + xf_rand_off3(3.0), detail, rough, lacun, nrm),
                  xf_fbm3(p + xf_rand_off3(4.0), detail, rough, lacun, nrm));
}

// ───────── Voronoi (블렌더 voronoi_f1 / smooth_f1, 3D)
float xf_vdist(float3 a, float metric, float e)
{
    a = abs(a);
    if (metric < 0.5) return length(a);
    if (metric < 1.5) return a.x + a.y + a.z;
    if (metric < 2.5) return max(a.x, max(a.y, a.z));
    return pow(pow(a.x, e) + pow(a.y, e) + pow(a.z, e), 1.0 / e);
}
void xf_voronoi_f1(float3 co, float scale, float rnd, float metric, float e, out float dist, out float3 col, out float3 pos)
{
    float3 c = co * scale; float3 cell = floor(c); float3 lp = c - cell;
    dist = 3.402823e38; col = vec3(0.0); pos = vec3(0.0);
    for (int k = -1; k <= 1; k++)
    for (int j = -1; j <= 1; j++)
    for (int i = -1; i <= 1; i++)
    {
        float3 off = float3(float(i), float(j), float(k));
        float3 pp = off + xf_hf3to3(cell + off) * rnd;
        float d = xf_vdist(pp - lp, metric, e);
        if (d < dist) { dist = d; col = xf_hf3to3(cell + off); pos = pp + cell; }
    }
    pos /= max(scale, 1e-8);
}
void xf_voronoi_sf1(float3 co, float scale, float smoothness, float rnd, float metric, float e, out float dist, out float3 col, out float3 pos)
{
    float3 c = co * scale; float3 cell = floor(c); float3 lp = c - cell;
    float s = clamp(smoothness / 2.0, 0.0, 0.5); s = max(s, 1e-30);
    dist = 0.0; col = vec3(0.0); pos = vec3(0.0); bool first = true;
    for (int k = -2; k <= 2; k++)
    for (int j = -2; j <= 2; j++)
    for (int i = -2; i <= 2; i++)
    {
        float3 off = float3(float(i), float(j), float(k));
        float3 pp = off + xf_hf3to3(cell + off) * rnd;
        float d = xf_vdist(pp - lp, metric, e);
        float3 cc = xf_hf3to3(cell + off);
        if (first) { dist = d; col = cc; pos = pp; first = false; continue; }
        float h = smoothstep(0.0, 1.0, 0.5 + 0.5 * (dist - d) / s);
        float corr = s * h * (1.0 - h);
        dist = lerp(dist, d, h) - corr;
        corr /= 1.0 + 3.0 * s;
        col = lerp(col, cc, h) - corr;
        pos = lerp(pos, pp, h) - corr;
    }
    pos = (pos + cell) / max(scale, 1e-8);
}

// 값 하나만 돌려주는 형태 (생성 코드용)
float  xf_vor_dist(float3 co, float sc, float r, float m, float e) { float d; float3 c, p; xf_voronoi_f1(co, sc, r, m, e, d, c, p); return d; }
float3 xf_vor_col (float3 co, float sc, float r, float m, float e) { float d; float3 c, p; xf_voronoi_f1(co, sc, r, m, e, d, c, p); return c; }
float3 xf_vor_pos (float3 co, float sc, float r, float m, float e) { float d; float3 c, p; xf_voronoi_f1(co, sc, r, m, e, d, c, p); return p; }
float  xf_vors_dist(float3 co, float sc, float s, float r, float m, float e) { float d; float3 c, p; xf_voronoi_sf1(co, sc, s, r, m, e, d, c, p); return d; }
float3 xf_vors_col (float3 co, float sc, float s, float r, float m, float e) { float d; float3 c, p; xf_voronoi_sf1(co, sc, s, r, m, e, d, c, p); return c; }
float3 xf_vors_pos (float3 co, float sc, float s, float r, float m, float e) { float d; float3 c, p; xf_voronoi_sf1(co, sc, s, r, m, e, d, c, p); return p; }

// ───────── 그라데이션 · 웨이브
float xf_gradient(float3 p, float ty)
{
    if (ty < 0.5) return p.x;                                           // 선형
    if (ty < 1.5) { float r = max(p.x, 0.0); return r * r; }            // 2차
    if (ty < 2.5) { float r = saturate(p.x); float t = r * r; return 3.0 * t - 2.0 * t * r; } // 이징
    if (ty < 3.5) return (p.x + p.y) * 0.5;                             // 대각선
    if (ty < 4.5) return atan2(p.y, p.x) / (2.0 * 3.14159265) + 0.5;    // 방사형
    if (ty < 5.5) { float r = max(0.999999 - length(p), 0.0); return r * r; } // 2차 구
    return max(0.999999 - length(p), 0.0);                                 // 구
}
float xf_wave(float3 co, float scale, float distortion, float detail, float dscale, float drough, float phase, float wtype, float dir, float profile)
{
    float3 p = (co * scale + 0.000001) * 0.999999;
    float n;
    if (wtype < 0.5)
    {
        if (dir < 0.5) n = p.x * 20.0; else if (dir < 1.5) n = p.y * 20.0; else if (dir < 2.5) n = p.z * 20.0; else n = (p.x + p.y + p.z) * 10.0;
    }
    else n = length(p) * 20.0;
    n += phase;
    if (distortion != 0.0) n += distortion * (xf_fbm3(p * dscale, detail, drough, 2.0, 1.0) * 2.0 - 1.0);
    if (profile < 0.5) return 0.5 + 0.5 * sin(n - 1.5707963);
    if (profile < 1.5) { n /= 2.0 * 3.14159265; return n - floor(n); }
    n /= 2.0 * 3.14159265; return abs(n - floor(n + 0.5)) * 2.0;
}

// ───────── 매핑 (블렌더 euler XYZ)
float3 xf_rotate_euler(float3 v, float3 r)
{
    float ci = cos(r.x), cj = cos(r.y), ch = cos(r.z), si = sin(r.x), sj = sin(r.y), sh = sin(r.z);
    float cc = ci * ch, cs = ci * sh, sc = si * ch, ss = si * sh;
    return float3(cj * ch * v.x + (sj * sc - cs) * v.y + (sj * cc + ss) * v.z,
                  cj * sh * v.x + (sj * ss + cc) * v.y + (sj * cs - sc) * v.z,
                  -sj * v.x + cj * si * v.y + cj * ci * v.z);
}
float3 xf_rotate_euler_inv(float3 v, float3 r)
{
    float ci = cos(r.x), cj = cos(r.y), ch = cos(r.z), si = sin(r.x), sj = sin(r.y), sh = sin(r.z);
    float cc = ci * ch, cs = ci * sh, sc = si * ch, ss = si * sh;
    return float3(cj * ch * v.x + cj * sh * v.y - sj * v.z,
                  (sj * sc - cs) * v.x + (sj * ss + cc) * v.y + cj * si * v.z,
                  (sj * cc + ss) * v.x + (sj * cs - sc) * v.y + cj * ci * v.z);
}
float3 xf_safe_div3(float3 a, float3 b) { return float3(b.x != 0.0 ? a.x / b.x : 0.0, b.y != 0.0 ? a.y / b.y : 0.0, b.z != 0.0 ? a.z / b.z : 0.0); }
float3 xf_mapping(float3 v, float3 loc, float3 rot, float3 scl, float ty)
{
    if (ty < 0.5) return xf_rotate_euler(v * scl, rot) + loc;                    // Point
    if (ty < 1.5) return xf_safe_div3(xf_rotate_euler_inv(v - loc, rot), scl);   // Texture
    if (ty < 2.5) return xf_rotate_euler(v * scl, rot);                          // Vector
    return normalize(xf_rotate_euler(xf_safe_div3(v, scl), rot));                   // Normal
}

// ───────── 컬러 램프 (구간 하나씩 이어 붙임)  mode: 0 선형 · 1 이징 · 2 B-스플라인(근사) · 3 카디널(근사) · 4 상수
float xf_rw(float t, float mode)
{
    if (mode > 3.5) return t >= 1.0 ? 1.0 : 0.0;
    if (mode > 0.5) return t * t * (3.0 - 2.0 * t);
    return t;
}
float3 xf_ramp3(float3 cur, float fac, float p0, float p1, float3 c0, float3 c1, float mode)
{
    float t = saturate((fac - p0) / max(p1 - p0, 1e-6));
    return fac > p0 ? lerp(c0, c1, xf_rw(t, mode)) : cur;
}
float xf_ramp1(float cur, float fac, float p0, float p1, float a0, float a1, float mode)
{
    float t = saturate((fac - p0) / max(p1 - p0, 1e-6));
    return fac > p0 ? lerp(a0, a1, xf_rw(t, mode)) : cur;
}

// ───────── 수학
float xf_safe_div(float a, float b) { return b != 0.0 ? a / b : 0.0; }
float xf_fmod(float a, float b) { return b != 0.0 ? fmod(a, b) : 0.0; }
float xf_wrap(float v, float mx, float mn) { float r = mx - mn; return r != 0.0 ? v - r * floor((v - mn) / r) : mn; }
float xf_pingpong(float a, float b) { return b != 0.0 ? abs(frac((a - b) / (b * 2.0)) * b * 2.0 - b) : 0.0; }
float xf_smin(float a, float b, float k) { if (k != 0.0) { float h = max(k - abs(a - b), 0.0) / k; return min(a, b) - h * h * h * k * (1.0 / 6.0); } return min(a, b); }
float xf_math(float op, float a, float b, float c)
{
    int o = int(op);
    switch (o)
    {
        case 0: return a + b;            case 1: return a - b;            case 2: return a * b;
        case 3: return xf_safe_div(a, b); case 4: return sin(a);          case 5: return cos(a);
        case 6: return tan(a);           case 7: return asin(clamp(a, -1.0, 1.0)); case 8: return acos(clamp(a, -1.0, 1.0));
        case 9: return atan(a);          case 10: return (a < 0.0 && b != floor(b)) ? 0.0 : (a < 0.0 ? (fmod(abs(b), 2.0) == 1.0 ? -pow(-a, b) : pow(-a, b)) : pow(a, b));
        case 11: return (a > 0.0 && b > 0.0) ? log(a) / log(b) : 0.0;
        case 12: return min(a, b);       case 13: return max(a, b);       case 14: return floor(a + 0.5);
        case 15: return a < b ? 1.0 : 0.0; case 16: return a > b ? 1.0 : 0.0; case 17: return xf_fmod(a, b);
        case 18: return abs(a);          case 19: return atan2(a, b);     case 20: return floor(a);
        case 21: return ceil(a);         case 22: return a - floor(a);    case 23: return a > 0.0 ? sqrt(a) : 0.0;
        case 24: return a > 0.0 ? 1.0 / sqrt(a) : 0.0; case 25: return sign(a); case 26: return exp(a);
        case 27: return a * 0.01745329252; case 28: return a * 57.295779513;
        case 29: return sinh(a);         case 30: return cosh(a);         case 31: return tanh(a);
        case 32: return a >= 0.0 ? floor(a) : ceil(a); case 33: return b != 0.0 ? floor(a / b) * b : 0.0;
        case 34: return xf_wrap(a, b, c); case 35: return abs(a - b) <= max(c, 1e-5) ? 1.0 : 0.0;
        case 36: return a * b + c;       case 37: return xf_pingpong(a, b);
        case 38: return xf_smin(a, b, c); case 39: return -xf_smin(-a, -b, c);
        case 40: return b != 0.0 ? a - floor(a / b) * b : 0.0;
    }
    return 0.0;
}
float3 xf_vmath(float op, float3 a, float3 b, float3 c, float s)
{
    int o = int(op);
    switch (o)
    {
        case 0: return a + b;   case 1: return a - b;   case 2: return a * b;   case 3: return xf_safe_div3(a, b);
        case 4: return cross(a, b);
        case 5: { float l = dot(b, b); return l != 0.0 ? b * (dot(a, b) / l) : float3(0, 0, 0); }
        case 6: return reflect(a, normalize(b));
        case 10: return a * s;
        case 11: { float l = length(a); return l != 0.0 ? a / l : float3(0, 0, 0); }
        case 12: return float3(b.x != 0.0 ? floor(a.x / b.x) * b.x : 0.0, b.y != 0.0 ? floor(a.y / b.y) * b.y : 0.0, b.z != 0.0 ? floor(a.z / b.z) * b.z : 0.0);
        case 13: return floor(a); case 14: return ceil(a);
        case 15: return float3(xf_fmod(a.x, b.x), xf_fmod(a.y, b.y), xf_fmod(a.z, b.z));
        case 16: return a - floor(a); case 17: return abs(a);
        case 18: return min(a, b); case 19: return max(a, b);
        case 20: return float3(xf_wrap(a.x, b.x, c.x), xf_wrap(a.y, b.y, c.y), xf_wrap(a.z, b.z, c.z));
        case 21: return sin(a); case 22: return cos(a); case 23: return tan(a);
        case 26: return a * b + c;
        case 27: return pow(abs(a), b);
        case 28: return sign(a);
    }
    return float3(0, 0, 0);
}
float xf_vmathf(float op, float3 a, float3 b)
{
    int o = int(op);
    if (o == 7) return dot(a, b);
    if (o == 8) return distance(a, b);
    return length(a);   // 9
}

// ───────── 색 섞기 (Mix 노드 · 색 모드)
float3 xf_rgb2hsv(float3 c)
{
    float cmax = max(c.r, max(c.g, c.b)), cmin = min(c.r, min(c.g, c.b)), cdelta = cmax - cmin;
    float v = cmax, s = cmax != 0.0 ? cdelta / cmax : 0.0, h = 0.0;
    if (s != 0.0)
    {
        float3 cc = (float3(cmax, cmax, cmax) - c) / cdelta;
        if (c.r == cmax) h = cc.b - cc.g; else if (c.g == cmax) h = 2.0 + cc.r - cc.b; else h = 4.0 + cc.g - cc.r;
        h /= 6.0; if (h < 0.0) h += 1.0;
    }
    return float3(h, s, v);
}
float3 xf_hsv2rgb(float3 hsv)
{
    float h = hsv.x, s = hsv.y, v = hsv.z;
    if (s == 0.0) return float3(v, v, v);
    if (h == 1.0) h = 0.0;
    h *= 6.0; float i = floor(h); float f = h - i;
    float p = v * (1.0 - s), q = v * (1.0 - s * f), t = v * (1.0 - s * (1.0 - f));
    if (i == 0.0) return float3(v, t, p);
    if (i == 1.0) return float3(q, v, p); if (i == 2.0) return float3(p, v, t);
    if (i == 3.0) return float3(p, q, v); if (i == 4.0) return float3(t, p, v); return float3(v, p, q);
}
float3 xf_mix_rgb(float ty, float f, float3 a, float3 b)
{
    int t = int(ty); float fm = 1.0 - f;
    switch (t)
    {
        case 0: return lerp(a, b, f);
        case 1: return a + b * f;
        case 2: return a * (fm + f * b);
        case 3: return a - b * f;
        case 4: return 1.0 - (fm + f * (1.0 - b)) * (1.0 - a);
        case 5: return float3(b.x != 0.0 ? fm * a.x + f * a.x / b.x : a.x, b.y != 0.0 ? fm * a.y + f * a.y / b.y : a.y, b.z != 0.0 ? fm * a.z + f * a.z / b.z : a.z);
        case 6: return lerp(a, abs(a - b), f);
        case 7: return lerp(a, min(a, b), f);
        case 8: return lerp(a, max(a, b), f);
        case 9: return lerp(a, float3(a.x < 0.5 ? 2.0 * a.x * b.x : 1.0 - 2.0 * (1.0 - a.x) * (1.0 - b.x),
                                      a.y < 0.5 ? 2.0 * a.y * b.y : 1.0 - 2.0 * (1.0 - a.y) * (1.0 - b.y),
                                      a.z < 0.5 ? 2.0 * a.z * b.z : 1.0 - 2.0 * (1.0 - a.z) * (1.0 - b.z)), f);
        case 16: { float3 scr = 1.0 - (1.0 - b) * (1.0 - a); return fm * a + f * ((1.0 - a) * b * a + a * scr); }
        case 17: return a + f * (2.0 * b - 1.0);
        case 18: return max(lerp(a, a + b - 2.0 * a * b, f), 0.0);
    }
    return lerp(a, b, f);
}
float3 xf_huesat(float hue, float sat, float val, float fac, float3 col)
{
    float3 hsv = xf_rgb2hsv(col);
    hsv.x = frac(hsv.x + hue + 0.5); hsv.y = saturate(hsv.y * sat); hsv.z *= val;
    return max(lerp(col, xf_hsv2rgb(hsv), fac), 0.0);
}
float3 xf_invert(float fac, float3 col) { return lerp(col, 1.0 - col, fac); }
float xf_maprange(float v, float fmin, float fmax, float tmin, float tmax, float clampOn)
{
    float r = (fmax != fmin) ? tmin + (v - fmin) / (fmax - fmin) * (tmax - tmin) : 0.0;
    if (clampOn > 0.5) r = tmax > tmin ? clamp(r, tmin, tmax) : clamp(r, tmax, tmin);
    return r;
}

// ───────── 레이어 웨이트 (Facing · Fresnel)
float xf_fresnel_d(float cosi, float eta)
{
    float c = abs(cosi); float g = eta * eta - 1.0 + c * c;
    if (g > 0.0) { g = sqrt(g); float A = (g - c) / (g + c); float B = (c * (g + c) - 1.0) / (c * (g - c) + 1.0); return 0.5 * A * A * (1.0 + B * B); }
    return 1.0;
}
float xf_layer_facing(float blend, float ndv)
{
    float f = abs(ndv);
    if (blend != 0.5) { blend = clamp(blend, 0.0, 0.99999); blend = blend < 0.5 ? 2.0 * blend : 0.5 / (1.0 - blend); f = pow(f, blend); }
    return 1.0 - f;
}
float xf_layer_fresnel(float blend, float ndv)
{
    float eta = max(1.0 - blend, 1e-5);
    return xf_fresnel_d(ndv, 1.0 / eta);
}

