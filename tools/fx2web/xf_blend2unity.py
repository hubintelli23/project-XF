# XF — 블렌더(.blend) 머티리얼 → 유니티 셰이더 · 머티리얼 · 애니메이션 변환기
# 사용법:  python xf_blend2unity.py 이펙트.blend  출력폴더
#   출력폴더를 유니티의 Assets/XF/BlenderFX 로 지정하면 바로 반영됩니다.
#   블렌더 설치 없이 .blend 파일을 직접 읽습니다. (Blender 4.x · 5.x 파일, 압축 파일 지원)
import sys, os, subprocess, tempfile, ctypes, ctypes.util
HERE = os.path.dirname(os.path.abspath(__file__))

def zstd_decompress(data):
    try:
        from compression import zstd               # Python 3.14+
        return zstd.decompress(data)
    except ImportError: pass
    try:
        import zstandard                            # pip install zstandard
        out = bytearray(); dctx = zstandard.ZstdDecompressor()
        with dctx.stream_reader(data, read_across_frames=True) as r:
            while True:
                chunk = r.read(1 << 20)
                if not chunk: break
                out += chunk
        return bytes(out)
    except ImportError: pass
    name = ctypes.util.find_library('zstd') or 'libzstd.so.1'
    z = ctypes.CDLL(name)
    z.ZSTD_findFrameCompressedSize.restype = ctypes.c_size_t; z.ZSTD_findFrameCompressedSize.argtypes = [ctypes.c_char_p, ctypes.c_size_t]
    z.ZSTD_getFrameContentSize.restype = ctypes.c_ulonglong; z.ZSTD_getFrameContentSize.argtypes = [ctypes.c_char_p, ctypes.c_size_t]
    z.ZSTD_decompress.restype = ctypes.c_size_t; z.ZSTD_decompress.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_size_t]
    out = bytearray(); pos = 0
    while pos < len(data):
        buf = data[pos:]; fl = z.ZSTD_findFrameCompressedSize(buf, len(buf))
        magic = int.from_bytes(buf[:4], 'little')
        if magic & 0xFFFFFFF0 == 0x184D2A50: pos += fl; continue
        cs = z.ZSTD_getFrameContentSize(buf, fl); dst = ctypes.create_string_buffer(cs)
        r = z.ZSTD_decompress(dst, cs, buf, fl); out += dst.raw[:r]; pos += fl
    return bytes(out)

def main():
    if len(sys.argv) < 3: print(__doc__ or 'python xf_blend2unity.py 파일.blend 출력폴더'); return
    src, out = sys.argv[1], sys.argv[2]
    data = open(src, 'rb').read()
    if data[:4] == b'\x28\xb5\x2f\xfd': data = zstd_decompress(data)
    elif data[:2] == b'\x1f\x8b':
        import gzip; data = gzip.decompress(data)
    if data[:7] != b'BLENDER': sys.exit('블렌더 파일이 아닙니다.')
    tmp = tempfile.mkdtemp(); raw = os.path.join(tmp, 'raw.blend'); open(raw, 'wb').write(data)
    mj = os.path.join(tmp, 'materials.json')
    subprocess.check_call([sys.executable, os.path.join(HERE, 'extract.py'), raw, mj], cwd=HERE)
    os.makedirs(out, exist_ok=True)
    subprocess.check_call([sys.executable, os.path.join(HERE, 'convert.py'), out, mj], cwd=tmp)
    import shutil; shutil.copy(os.path.join(HERE, 'XF_BlenderNodes.hlsl'), os.path.join(out, 'Shaders', 'XF_BlenderNodes.hlsl'))
    print('완료 →', out)

if __name__ == '__main__': main()
