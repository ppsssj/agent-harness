# Cogic U4 준비 (명세, 독립 인수 테스트, 동결)

U4는 구현하지 않았다. 개선된 Agent Harness가 준비되면 같은 조건 비교 실험 후보로 쓴다.

## 범위 (집계 Inspector, props를 관계별로 요청 시 표시)
- 대상 파일(예상): `webview-ui/src/components/AggregatePanel.tsx`, `Inspector.tsx`(컴포넌트 분리), 새 파일 1개(`JsxPropsList.tsx`).
- 기존 관계 목록 유지. 사용 위치 데이터가 있는 관계(props, spread, children 중 하나)에만 `Props` 버튼(`aria-expanded`). 기본은 모두 접힘. 펼치면 그 관계의 사용 위치별 props를 기존 `JsxPropsList`로 표시. 합치지 않음. 단일 관계 패널, 노드 Relations 목록은 불변.
- 금지: Analyzer, GraphPayload, `src/` 변경, 렌더러 변경.
- 명세 전문: `examples/cogic-u4/SPEC.md`

## 시작 커밋
Cogic `feat/post-study-preparation` `9fb407170f073dfcafd86b869f8bb9757790e080` (tree `07e3b85c903870e354223f6e452d09b71e7910f9`). PR #121(U3)과 독립이다.

## 독립 인수 테스트 (`examples/cogic-u4/acceptance/acceptance_u4.mjs`)
실제 VS Code Host, Playwright 하네스. 전용 픽스처(`fixture/`: Page.tsx의 Header는 `<Card>`를 2곳, Footer는 spread 포함 1곳, Plain은 props 없음). 11개 검사:
U1 목록 3개와 순서, U2 기본 접힘, U3 새 버튼 외 텍스트 동일, U4 버튼 유무(Header, Footer 있음, Plain 없음), U5 펼침(2개 사용 위치), U6 사용 위치 구분과 순서, U7 다른 관계 불변과 합치기 없음, U8 spread 표시, U9 접기 복귀, U10 키보드(Enter), U11 노드 Inspector 불변. 기준선은 시작 커밋에서 기록(`baseline-start.json`).

## 검증
| 대상 | 결과 |
|---|---|
| 시작 커밋 그대로 | 실패(U4 등, 기능 없음) |
| 결함 7종(기본 펼침, 모든 관계에 버튼, 버튼 하나가 전체 펼침, 첫 사용 위치만, aria-expanded 없음, 접기 불가, 기존 목록 텍스트 변경) | 모두 실패로 검출 |
| 참조 구현 | 11/11 통과 |
검출 8/8 (`validation-summary.json`).

## 공개 사항 (소유자 확인 필요)
테스트가 옳은지 확인하려고 **비공개 참조 구현**을 만들었다. 지시("U4 직접 구현 금지")를 받기 전에 만든 것이다. 어떤 저장소에도 없고(Cogic 브랜치, 하네스 저장소, Context Pack 어디에도 없음), 하네스 입력으로 쓰지 않는다. 위치는 로컬 `C:\dev\harness-runs\u4-private\` 이며 diff의 SHA-256만 `FREEZE.json`에 있다. 원하면 삭제한다(검증 결과는 이미 기록됨).

## 동결 (`examples/cogic-u4/FREEZE.json`)
SPEC.md, 인수 테스트, 기준선, 픽스처, 검증 요약의 SHA-256, 시작 커밋과 tree.

## 실험 후보 평가
- **U4 (권장)**: 변경 3개 파일, 자동 판정(11개 검사), 컨텍스트 부담이 큼(`Inspector.tsx` 약 2000줄, `AggregatePanel.tsx` 245줄을 읽고 분리 리팩터링 필요)이라 Context Pack과 토큰 예산 제어의 효과가 드러나기 좋다. 이전 U2b(8번 응답, 하한 295,285 토큰으로 중단)와 비슷한 부담 구조다.
- Q2/Q4/Q5: Analyzer와 데이터 모델 변경이 포함되어 범위가 커서 U4 이후.
- 라벨 겹침 개선: 판정이 시각적이라 독립 자동 인수 테스트에 부적합.

## 등록한 항목 (Cogic 이슈)
#122 React Flow 큰 프로젝트에서 줌 불가(조사 항목), #123 라벨 겹침 개선(U4 이후).

## 현재 PR 상태
Cogic #121(U3) Draft, 병합 대기(화면 승인 필요). 핵심 화면: `C:\dev\harness-runs\ah17-evidence\review\key-screens\README.md`.
