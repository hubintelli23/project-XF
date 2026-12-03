# XF 『신스에테르0』 테스트 빌드 v0.6.0

기획서(projactXF_신스에테르0, 연대기, 등장인물 능력 체계, xf 셀)를 바탕으로 만든 3인칭 백뷰 액션 JRPG 테스트 버전.
외부 라이브러리 없이 WebGL로 직접 그리므로 GitHub Pages에 폴더째 올리면 바로 실행됩니다.

## 구조
- `index.html` — 화면 구조(HUD·메뉴·터치 버튼)만
- `css/style.css` — 디자인
- `js/assets/` — **에셋 (나중에 추가·교체)**
  - `avatars.js` 아바타 외형 · `weapons.js` 무기 · `effects.js` 스킬·전투 이펙트 · `background.js` 배경(색감·소품·조명·안개)
  - 각 파일 맨 위 주석에 추가 방법
- `js/data.js` — 기획서 데이터(캐릭터·기술·조력자·적·연대기) ← 수치 조정은 여기서
- `js/engine.js` 렌더러 · `js/actors.js` 공통 인체 리그/포즈/애니메이션 · `js/world.js` 제1지역 배치·충돌
- `js/game.js` 전투·싱크로 게이지·적 AI·보스 · `js/ui.js` HUD/메뉴 · `js/input.js` 조작 · `js/audio.js` 효과음 · `js/main.js` 부팅

## 버전 갱신
`js/data.js`의 `XF.VERSION`과 `index.html`의 `?v=` 값을 함께 올리면 브라우저 캐시 문제 없이 새 버전이 적용됩니다.

변경 내역은 `updates.json` 참고.

## 캐릭터 모델 교체 (v0.6.2)
- `models/synthe.glb`, `models/zero.glb` 가 있으면 도형 캐릭터 대신 그 모델을 그립니다. 없으면 예전 도형 캐릭터.
- VRoid 등에서 만든 VRM 은 `python3 tools/vrm2web.py 원본.vrm models/synthe.glb` 로 변환 (numpy, Pillow 필요).
- GitHub Pages 에서 동작합니다. 내 컴퓨터에서 index.html 을 더블클릭해 열면 브라우저 보안 때문에 모델을 못 읽으므로 도형 캐릭터로 나옵니다 (로컬 확인은 `python3 -m http.server` 로).

## 블렌더 이펙트 (v0.6.3)
- `fx/xf_fx.json` 이 있으면 신스 · 제로 · 하모닉 싱크로의 공격 · 스킬에 블렌더 이펙트(파티클 포함)가 나옵니다. WebGL2 · WebGL1 모두 지원.
- 새 이펙트 추가: 컬렉션별 FBX 를 폴더에 모아 `python tools/fx2web/fx2web.py XF_Skills.blend FBX폴더 fx` → 행동 연결은 `js/assets/blenderfx.js` 의 MAP.

## v0.6.6
- 발광(블룸): js/post.js — 장면을 텍스처에 그린 뒤 밝은 부분만 뽑아 3단계로 흐려서 더함. 설정에서 세기 조절.
- 마스터 모드(` 또는 F2) 아래쪽 '버스트 모드': 무한 유지 / C 버스트 종류 / V 버스트 스킬.
- 스킬 공중제비: game.js flipPose · G.flip(시간, 방향, 높이), 어떤 스킬이 도는지는 blenderfx.js onAct.

## v0.6.7
- 연습장: world.js 의 RP 방(캡슐실 북쪽). 허수아비는 game.js practice() / G.resetDummies, 측정값은 G.practice.
- 마스터 모드 전투 보조: G.master.noCd · fullUlt · invuln (localStorage 에 저장).
- 발광: post.js(화면 밝은 부분) + blenderfx.js draw(true)(이펙트 전용 발광 버퍼). 세기는 설정의 '이펙트 발광' · '발광(블룸) 세기'.
