# PR 리뷰 현황

기준: 2026-12-02, GitHub 상태 기준.
범위: Ryan의 PR #60~#69와 그 후속. 본인 PR(#70, #71)은 리뷰 대상이 아니라 충돌 여부만 적었습니다.

"게시됨"은 GitHub에 이미 올라간 코멘트, "미게시"는 초안만 있는 코멘트입니다.

## 한눈에

| PR | 내용 | 상태 | 남은 blocking | main과 충돌 |
|---|---|---|---|---|
| #59 | Task 3 | 머지됨 | - | - |
| #60 | Redis key design | 머지됨 | - | - |
| #64 | Task 1 | 머지됨 | - (인용 누락, 아래 참고) | - |
| #65 | Task 2 | 머지됨 | - (인용 누락) | - |
| #66 | Task 5 | 머지됨 | - (인용 누락) | - |
| #61 | Neo4j graph model | Changes requested | 2건 (게시됨) | `CITATIONS.md`, `REVISIONS.md` |
| #62 | Redis loader | Approved | main merge 1건 (게시됨) | `CITATIONS.md` |
| #63 | Neo4j loader | Changes requested | 2건 (1건 게시, 1건 미게시) | base가 #61 브랜치 |
| #67 | Task 7 | 리뷰 전 | 1건 + 인용 (미게시) | 없음 |
| #68 | Task 12 | 리뷰 전 | 1건 + 인용 (미게시) | 없음 |
| #69 | Data checks | 리뷰 전 | 2건 (미게시) | `CITATIONS.md` |
| #70 | Task 4 (본인) | 리뷰 대기 | - | `REVISIONS.md` |
| #71 | Task 6 (본인) | 리뷰 대기 | - | 없음 |

충돌은 모두 `docs/` 표의 끝에 행을 추가하다 생긴 것이라, `main`을 merge해서 두 행을 모두 남기면 풀립니다.

## 머지된 PR의 후속

- **Task 1, 2, 5의 AI 인용이 main에 없습니다.** #64~#66은 인용 없이 머지됐고, 인용 15는 아직 열려 있는 #69 안에 있습니다. #69가 머지되면 해결되고, #69가 늦어지면 따로 넣어야 합니다.
- #60 리뷰 4건은 모두 반영됐습니다(세션 `cart_id` 제거, `user_sessions` 제거, `recent:*` TTL, 인용 "Adapted").

## 열린 PR

### #61 Neo4j graph model

게시된 blocking 2건이 아직 반영되지 않았습니다(마지막 커밋 11/30).

1. **question (blocking):** Task 12에서 취소 주문을 셀지. 지금은 `CANCELLED` PURCHASE 2,207건이 포함됩니다. 제외하면 1위가 13,118 → 12,841로 바뀌고 Top 3는 같습니다.
2. **issue (blocking):** sync 절은 주문이 참조할 때만 `Product`를 MERGE한다고 되어 있어, 안 팔린 상품이 빠집니다. 로더와 #69는 전체 상품을 전제합니다.

미게시(non-blocking):
- `quantity`, `variant_id`, `ordered_at`, `User.name`은 쓰는 곳이 없음 (`order_item_id`는 건수 확인에 필요)
- rev 15에 Shared IDs 변경(`variant_id`, `order_item_id`) 언급
- praise: `User`, `Category`를 남긴 근거 설명

main과 `CITATIONS.md`, `REVISIONS.md`가 충돌합니다.

### #62 Redis loader

Approved 상태입니다. 남은 건 main merge뿐이고, 요청은 게시했습니다.

미게시(non-blocking, 승인했으니 선택 사항):
- 데모 세션이 7일 규칙을 어김: DESKTOP은 `NOW` − 14일 생성이라 새로 생성해도 걸림
- PR 본문에 `user_sessions`, 예전 테스트 개수가 남아 있음
- `SARAH`와 180일 상수 중복, `events.jsonl` 두 번 읽기
- `test_task2_order`가 2027년 5월 말쯤부터 실패

### #63 Neo4j loader

base가 `neo4j/graph-model`이라 #61 다음에 들어갑니다.

1. **issue (blocking, 게시됨):** `pytest`가 실제 그래프를 지움 (128,830 → 29개 노드)
2. **issue (blocking, 미게시):** 샘플이 남은 그래프에서 #68의 `test_task12.py`가 실패(2행, 3행 기대). CI에서는 이 파일이 먼저 돌아 둘 다 main에 들어가면 CI가 깨질 것으로 예상됩니다.

   ```markdown
   issue (blocking): With the samples left in the graph, `test_task12.py` from #68 fails for me (2 rows, expects 3). This file runs first, so I think CI would go red once both are on main. CI starts empty, so skipping on a non-empty graph wouldn't cover it. Maybe clean up after the tests, or loosen the assert in #68?
   ```

미게시(non-blocking):
- 사용자 행 전체를 파라미터로 보내 `password_hash`, `email`까지 Neo4j로 전송됨 (저장은 안 됨)
- `TASK12` 쿼리가 #68과 중복

### #67 Task 7

리뷰 코멘트가 아직 없습니다.

1. **issue (blocking):** `cart_item`을 INNER JOIN해서 빈 ACTIVE 카트가 빠짐. 지금 데이터엔 0건이지만 과제는 "all active carts"

   ```markdown
   issue (blocking): I think the inner join on `cart_item` would drop an ACTIVE cart with no items. We don't have any in the generated data, but a user can empty a cart and the task asks for all active carts. How about `LEFT JOIN` for `cart_item` and `product_variant`, with `COALESCE(..., 0)` on the sums? `line_count` would become `COUNT(ci.variant_id)` if we keep it, and the `>= 1` and `total > 0` asserts would change too.
   ```
2. **suggestion:** Task 7 인용을 이 PR로 이동

nit: `line_count`, `updated_at`은 과제 범위 밖

### #68 Task 12

리뷰 코멘트가 아직 없습니다.

1. **issue (blocking):** `len(rows) == 3` 실패 (#63의 2번과 같은 문제. 어느 PR에서 고쳐도 됨)

   ```markdown
   issue (blocking): `len(rows) == 3` fails for me when the graph has the sample data (2 rows). I left details in #63, and fixing it in either PR sounds good to me.
   ```
2. **suggestion:** Task 12 인용을 이 PR로 이동

thought: #61에서 취소 주문을 빼기로 하면 이 쿼리에도 필터 필요. 다른 헤드폰을 포함해도 Top 3가 같아서 지금의 제외 방식은 괜찮음.

### #69 Data checks

리뷰 코멘트가 아직 없습니다. 이슈 #17의 항목은 모두 충족하고, 제 데이터에서 13개 검사가 모두 통과합니다.

1. **suggestion (blocking):** 미래의 `expected_delivery_date`는 정상이므로 코드는 그대로 두고, `generator/README.md`의 "Time" 절에 예외를 추가

   ```markdown
   suggestion (blocking): Thanks for flagging `expected_delivery_date`. I think the data is right, since a future delivery date is normal, so I'd keep your code. Could we add the exception to the "Time" section of `generator/README.md`? It still says every timestamp is at or before `NOW`.
   ```
2. **question (blocking):** 다른 문서가 #17에 더 많은 검사를 약속함(`generator/README.md`의 "Rules across files"와 value list, `schema/mongo/README.md`의 event shape와 `base_price`). 검사를 추가할지, 문서를 줄일지

   ```markdown
   question (blocking): You covered everything in #17. The gap is in our other docs, which promise more from it than the issue does: `generator/README.md` lists "Rules across files" and the value lists, and `schema/mongo/README.md` lists event shapes and `base_price` = lowest variant price. I'd lean toward adding those checks, but with 12/4 coming up I'm also fine with changing the docs to match. What do you think?
   ```

nit: `MIN_VOLUMES`, `MIN_EVENTS`가 `generator.config`의 `MINIMUMS`와 중복

이 PR이 머지되면 위의 Task 1, 2, 5 인용 누락도 해결됩니다. #67, #68의 인용을 각자 PR로 옮긴다면 이 행은 #17만 다루도록 바꿔야 합니다.

### #70, #71 (본인)

- #70은 `REVISIONS.md`에서 main과 충돌합니다(rev 16 추가 위치).
- 번호: rev 15는 #61, 인용 12~15는 #61·#62·#63·#69가 쓰고 있어 #70의 rev 16, #71의 인용 16과 겹치지 않습니다.
