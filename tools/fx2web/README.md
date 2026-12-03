# fx2web — 블렌더 이펙트를 웹 게임으로 (v0.6.6)

```
python fx2web.py XF_Skills.blend FBX폴더 ../../fx
```
- 필요: Python 3, numpy, Pillow (압축된 .blend 는 zstandard 또는 libzstd)
- FBX폴더 안(하위 폴더 포함)의 FBX 를 모두 읽고, 각 FBX 안 오브젝트 이름으로 .blend 컬렉션을 자동으로 찾습니다.
- 파일 이름 → 이펙트 id 는 fx2web.py 의 IDS 표 (s1~su 신스, z1~zu 제로, h1~hu 하모닉).
- 머티리얼(셰이더 노드 + 노드 키) · 파티클 시스템은 .blend 에서, 모양(모디파이어 적용)과 위치 · 회전 · 크기는 FBX 에서 읽습니다 — FBX 에서 위치를 고치면 그대로 반영됩니다.
- 파티클: 방출(Emitter) + 표시 방식 '컬렉션' / '오브젝트' 를 지원 (개수 · 방출 시작/끝 · 수명 · 법선 속도 · 중력 · 크기/무작위 · 회전(법선) · 컬렉션에서 무작위 선택).
  인스턴스 모양은 FBX(예: Bolt_effect.fbx) 에서, 없으면 .blend 의 메시를 직접 읽습니다.
- 블렌더 기준: 캐릭터는 원점에서 +Y 방향, 1 단위 = 1 m.
