# AH-16 Q3 디자인 확정 및 제품 검증 결과

Cogic PR #120(Draft 유지, 머지·배포 없음). 이번 단계의 **하네스 AI 호출은 0회**다. 제품 수정(디자인, export 수정, 회귀 테스트)은 직접 작성했다.

## A. 제품 개발 상태
- 완료: 소유자 라벨 디자인(폰트·색·여백 불변, 최대 3개 prop, 단일 사이트 `1 site` 생략, 복수 사이트 `N sites`, 값이 다르면 `name: N values`, 생략된 prop `+N more props`, spread는 `+ spread`).
- 완료: export 결함 수정 (확대 상태 export에 props 라벨이 들어가던 문제).
- 완료: 집계 엣지 라벨 숨김을 순수 함수 `propsLabelForDrawnEdge`로 분리, 단위 테스트 3건.
- 미완료/제한: 집계 JSX 엣지의 화면(UI) 검증은 NOT_RUN. 픽스처와 포트폴리오 모두 한 컴포넌트 쌍에 JSX 관계가 하나뿐이라 집계 상태를 만들 수 없었다.

## B. 디자인 변경
증거: `C:\dev\harness-runs\ah16-evidence\review\design-change\` (AH-15 디자인 vs AH-16 디자인, 같은 카메라).

## C. 회귀 확인
| 항목 | 결과 |
|---|---|
| 필수 결정적 검사(lint, lint-webview, typecheck, compile, unit 32, build-all) | PASS |
| 호스트 테스트 전체 (`npm test`) | PASS 697 |
| 화면 인수 v2 (19개 검사) | PASS 19/19 |
| 회귀 테스트 결함 주입 검증 | 21/21 검출 |
| 기하 지문 Before/After 19단계 (노드·엣지·기존 라벨) | PASS 차이 0 |
| Inspector 대조: App 3개 + Toolbar 2개 관계 | PASS 5/5 |
| JPG/HTML/SVG export: 줌아웃 vs 확대 | PASS (SVG·JPG 바이트 동일, HTML은 내보낸 시각 6바이트만 다름) |
| 집계 엣지 라벨 숨김 | 단위 PASS, UI NOT_RUN |
| Mac Ctrl+휠 | NOT_RUN |

검사 도구 결함 1건(기록): 인수 스크립트 C8 정규식에 백스페이스 제어문자 2개가 섞여 있어 C8이 잘못 FAIL로 나왔다. 제품 결함 아님. 도구 파일만 수정해 19/19. 저장소 및 제품 파일에는 제어 문자 없음.

export 결함(확인됨): AH-15 빌드에서 확대 상태 export에 props 라벨이 JPG/SVG/HTML로 들어갔다(`export-before-fix`). 원인은 라벨이 화면 상태에서 만들어지는데 export 경로가 필터링하지 않은 것. scene.ts 2줄 추가 1줄 삭제로 수정, 수정 후 `export-after-fix`에서 줌아웃/확대 결과가 동일.

## D. 성능 (Before = props 라벨 없음, After = 현재. 5+5회 교차 실행, 평균)
| 지표 | 픽스처 | 실제 프로젝트(포트폴리오 81노드/163엣지/JSX 33) |
|---|---|---|
| rAF 중앙값 | 16.7 → 16.7 (0%) | 16.7 → 16.7 (0%) |
| rAF p95 | 16.8 → 16.8 (0%) | 16.8 → 16.8 (0%) |
| 50ms 초과 프레임 | 0 → 0 | 0 → 0 |
| 장면 프레임 중앙값 | 0.58 → 0.74 ms (+27.6%) | 3.68 → 4.44 ms (+20.7%) |
| 장면 프레임 최대 | 2.22 → 2.64 ms | 7.58 → 8.06 ms (+6.3%) |
| 엣지 재구성 최대 | 1.42 → 1.78 ms | 7.16 → 7.60 ms (+6.1%) |
| draw call | 9 → 10 | 16 → 17 |
| JS 힙 최대 | 18.1 → 20.8 MB | 68.3 → 68.3 MB |
rAF는 60Hz VSync 때문에 16.7ms에 고정된다(승인된 한계). 그래서 장면 자체 시간을 함께 본다. 절대값은 모두 1ms대~8ms로 프레임 예산(16.7ms) 안이다. 퍼센트가 큰 항목은 기준값이 작기 때문이다. 무효 실행 1건(fixture before-3, 창 스로틀로 rAF 1000ms)은 제외하고 같은 조건으로 재실행했다(원본은 `INVALID-before-3-throttled.json.txt`로 보존).

## 실제 프로젝트 (포트폴리오) 관찰
- 줌 1.0: 라벨 0. 줌 1.15 이상: props 라벨 8개 생성(그중 화면 안에 보이는 것은 1개).
- 라벨-카드 겹침 0, 라벨-그룹 헤더 겹침 0, 라벨-다른 라벨 겹침 0.
- **라벨-다른 엣지 겹침 5건** (줌 1.15, 1.4, 2.0에서 같은 5건). 라벨 상자가 다른 엣지 선 위에 놓인다. 선택 가능한 개선 사항으로 소유자 판단 필요.
- 이 프로젝트에서 화면 안 라벨은 1개뿐이라 라벨 밀도 평가는 제한적이다.
- 확대 전환 GIF에서 라벨 수는 0,0,0,8,8,… 로 한 번 나타난 뒤 사라지지 않는다.

## F. 증거 (절대 경로)
- 검토 순서 안내: `C:\dev\harness-runs\ah16-evidence\review\INDEX.md`
- 변경 영역 확대 비교: `...\review\compare-crops\`, 전체 화면: `...\review\compare-full\`, 원본: `...\review\originals\`
- GIF: `C:\dev\harness-runs\ah16-evidence\review\zoom-transition-large.gif`
- export: `...\ah16-evidence\export-before-fix\`, `...\export-after-fix\`
- 성능 원자료: `...\ah16-evidence\perf\` (`perf-summary.json`)
