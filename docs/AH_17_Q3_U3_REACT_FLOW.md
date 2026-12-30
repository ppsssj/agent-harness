# AH-17 Q3 U3: React Flow 연동 (결과, U4 계획, 개선 항목)

Cogic Draft PR #121 (`feat/q3-u3-react-flow`, base `feat/post-study-preparation`). 병합하지 않았다.

**분류:** Claude 직접 구현 + 결정적 검증. 하네스 AI 호출 0회. 하네스 자율 구현 성공 사례로 집계하지 않는다.

## 1. 구현 범위 (Cogic, +95/−7, `webview-ui/src` 4개 파일)
- `components/CanvasPane.tsx`: `ControlEdge`가 `data.jsxProps`를 라벨로 그림. 줌 연동 컴포넌트가 공통 `propsLabelVisible`로 표시 여부를 계산해 알림. 화면용 React Flow만 Provider로 감쌈.
- `components/CanvasPane.css`: `.cgPropsLabel`(여러 줄). 글자 크기, 색, 여백은 기존 엣지 라벨 그대로.
- `components/routedEdge.ts`: `useLabelPoint`에 선택 인자 `size`(기존 호출 불변).
- `propsLabelContext.ts` (신규): 캔버스별 Context, 기본값 off. export용 임시 캔버스에는 Provider가 없어 export에는 항상 라벨이 없음. 모듈 전역 상태가 없어 캔버스 인스턴스·렌더러 전환 간 간섭이 없음.
- 변경하지 않음: Analyzer, GraphPayload, 공유 모듈, WebGL 장면 코드, 레이아웃, 엣지 라우팅.

## 2. 검증 결과
| 항목 | 결과 |
|---|---|
| 호스트 전체 테스트 | PASS 697 |
| lint / typecheck / build:all | PASS (lint 오류 0, 경고 기존과 동일 7 / 93) |
| 줌 순서 WebGL vs React Flow (29단계) | PASS 줌 값, 단계별 라벨 수, 라벨 텍스트 모두 동일. 첫 표시 줌 1.1516 (1.0307에서는 숨김) |
| Alt 줌, Ctrl 줌 | PASS 두 렌더러 모두 Before와 동일, 1.1516에서 라벨 5개 |
| 레이어 고정 | WebGL PASS(Before와 동일). React Flow는 View 버튼이 비활성(설계상 N/A) |
| Focus (Card 선택) | PASS 줌·레이어 Before와 동일 |
| policy fixed | PASS 라벨 없음 |
| 집계 엣지 (전용 픽스처) | WebGL 7/7, React Flow 5/5. 집계에 라벨 없음, 일반 JSX 엣지 라벨 유지, Inspector 텍스트 Before와 동일 |
| 렌더러 전환 (WebGL→RF→WebGL→RF) | PASS 8/8, 상태 간섭 없음 |
| Export | WebGL 변경 없음. React Flow JPG는 Before와 픽셀 동일, SVG/HTML 차이는 무작위 클래스 ID와 내보낸 시각뿐 |
| WebGL 회귀 | 화면 인수 19/19, 기하 지문 19단계 차이 0 |

검증 도구 문제(제품 결함 아님) 기록: React Flow 노드가 `role="button"`이라 `/Save/i`가 `save()` 노드를 선택(`Save…` 정확 이름으로 수정), 노드 사각형이 월드가 아니라 프레임 클라이언트 좌표, 스크린샷 타임아웃 flake로 일부 재실행, 스로틀된 실행 제외.

## 3. 성능 (Before = props 라벨 없음, After = U3 빌드, 5+5회 평균)
| 지표 | fixture RF | fixture WebGL | portfolio depth2 WebGL | portfolio depth1 RF |
|---|---|---|---|---|
| rAF 중앙값 | 16.70→16.70 | 16.70→16.70 | 16.70→16.88 | 17.58→17.52 |
| rAF p95 | 16.8→16.8 | 16.8→16.8 | 16.80→17.10 | 18.30→18.30 |
| 50ms 초과 프레임 | 0→0 | 0→0 | 0→0 | 0→0 |
| 장시간 작업 | 0→0 | 0→0 | 1.0→1.2 (최대 54ms 동일) | 0→0 |
| JS 힙 최대(MB) | 18.8→18.9 | 18.5→22.2 | 68.8→70.2 | 25.1→26.7 |
| DOM 요소 최대 | 403→408 | 178→178 | - | 694→694 |
| 장면 프레임 중앙값(ms) | - | - | 3.76→4.52 (+20%) | - |
| 엣지 재구성 최대(ms) | - | - | 6.62→9.56 | - |
rAF는 60Hz VSync로 16.7ms 고정(승인된 한계). 최대값 지표는 실행 1건씩의 이상치가 좌우한다(장면 16.8ms 1건, 프레임 33.1ms 1건, 모두 50ms 한도 이내). WebGL과 React Flow 수치를 비교해 우위를 주장하지 않는다.
portfolio depth2 React Flow는 **측정 불가**: Before 빌드에서도 줌이 0.0955에서 변하지 않음(휠, 합성 이벤트 모두). 기존 현상이며 이번 범위에서 조사하지 않았다. 그래서 React Flow 실제 프로젝트는 depth 1로 측정했고 화면 안 라벨이 0개였다(라벨이 그려진 React Flow 성능은 fixture 5개만).

## 4. 겹침 개선 항목 (별도 등록, 이번 단계에서 수정하지 않음)
우선순위: ① 라벨-카드 ② 라벨-라벨 ③ 라벨-다른 엣지. 방향: 노드 배치와 엣지 경로는 바꾸지 않고, 라벨 위치 조정 또는 표시 우선순위로 검토.
측정(Cogic `webview-ui/src`, WebGL, 줌 1.15 및 1.4, 프로젝트 전체 라벨 42개):
| 구분 | 전체 42개 | 화면 안 3개 | 화면 밖 39개 |
|---|---|---|---|
| 카드와 겹침 | 1 | 0 | 1 |
| 라벨끼리 겹침 | 2 | 0 | 2 |
| 다른 엣지와 겹침 | 39 | 3 | 36 |
화면 안 라벨 3개는 모두 엣지 위에 놓이지만 라벨 상자가 엣지 위에 그려져 글자는 읽힌다(스크린샷 확인, OCR 측정은 아님). 표본이 3개뿐이라 일반화하지 않는다. 화면 밖 36건이 실제 가독성 저하인지는 해당 위치를 화면에 가져와 따로 봐야 한다.

## 5. U4 구현 계획 (이번 단계에 포함하지 않음)
- 대상: 집계 엣지의 Inspector 목록(`Inspector.tsx`, "AGGREGATED RELATIONS"). 현재 관계별 항목에는 사용 위치만 있고 props가 없다(Before와 동일).
- 방향: 기존 목록 유지. 각 관계 항목에 접힌 "props" 펼치기를 추가해 펼치면 그 관계의 사용 위치별 props를 기존 단일 JSX 관계 Inspector와 같은 컴포넌트로 표시. 기본은 접힘. 집계된 props를 하나로 합치지 않고 사용 위치별로 구분. 단일 JSX 관계 Inspector는 불변.
- 검증: 집계 픽스처에서 펼침 전후 Inspector 텍스트, 단일 관계 Inspector Before 대비 동일, 호스트 테스트.

## 6. 미검증
React Flow 실제 프로젝트 라벨 밀집(줌 불가 + 화면 내 0개), macOS Ctrl+휠, 라벨 겹침 개선, U4.

## 7. 증거 (절대 경로)
`C:\dev\harness-runs\ah17-evidence\review\INDEX.md` (검토 순서), `...\review\compare-crops\`, `...\review\compare-full\`, `...\review\renderer-compare\`, `...\review\originals\`, GIF `...\review\gif\zoom-transition-reactflow.gif`, `...\review\gif\zoom-transition-webgl.gif`. 원자료와 성능: `...\ah17-evidence\queue2\`, `...\queue3\`, `perf-summary-ah17.json`.
