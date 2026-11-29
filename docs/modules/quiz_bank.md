> 초안 (2026-11-30). 담당자가 읽고 고쳐서 확정한다.

# worker/tutor/bank.py — 개념 퀴즈 문제 은행 (013)

- **한 줄 설명:** 튜터가 퀴즈를 낼 때마다 LLM 으로 새로 만들지 않고, 미리 만들어 둔 문제를 꺼내 쓴다. 퀴즈마다 기다리던 시간 중 출제 + 내용 검사(약 6초)를 없앤다.
- **왜 괜찮은가:** 출제 호출(`quiz.build_user`)은 사용자 정보를 받지 않는다(종류·개념·설명·쌍/용어만). 그래서 미리 만들어도 문제 문장은 같다. 어떤 개념을 어떤 종류로 물을지, 설명할지, 끝낼지는 그대로 튜터(Opus)가 정한다. 튜터의 규칙 글과 도구는 바꾸지 않았다.
- **입력:** `quiz_bank` 표(013), `concept_answers.bank_quiz_id`(013), 세션(`tutor.agent.Session`)의 사용자·개념 지도·목표 개념. 꺼내는 자리는 `Session.quiz_maker` 이고 `tutor/api.py` 의 `new_session` 이 `BankQuizMaker(_connect)` 를 넣는다.
- **하는 일 (꺼내기):** 열쇠는 (개념, 종류, variant). variant 는 헷갈리는 쌍의 pair, 짝 맞추기의 terms 를 JSON 글자로 쓴 것이다. 짝 맞추기는 카드의 목표 개념에 따라 용어가 달라져서 개념·종류만으로 찾지 않는다(`agent.quiz_spec`, `make_quiz` 와 같은 규칙). `active` 이고, 만들 때의 개념 설명 해시가 지금 설명과 같고, 그 사용자가 아직 안 푼 문제(`concept_answers.bank_quiz_id`, source 가 tutor 든 review 든) 중에서 무작위로 하나를 낸다. 꺼낼 때마다 `quiz.shuffle` 로 보기·칩·사례 순서를 다시 섞는다. `reviewed = false` 인 문제도 낸다. 문제를 막는 것은 `active = false` 뿐이다.
- **하는 일 (없을 때):** 안 푼 문제가 없으면 지금처럼 `quiz.generate` 로 새로 만들어 내고, 그 문제를 은행에 넣는다(`reviewed = false`). 은행에 못 넣어도 퀴즈는 나간다.
- **하는 일 (뒤에서 채우기):** 마지막 안 푼 문제를 꺼냈거나 새로 만들어 냈으면, 뒤에서(스레드) 문제 하나를 더 만들어 채운다. 같은 열쇠는 한 번에 하나만 채우고(`_FILLING`), 실패해도 세션에는 영향이 없다(경고 로그만).
- **하는 일 (미리 채우기):** `python -m tutor.bank fill` 이 카드들의 목표 개념 + 선수 개념 × 종류마다 `--per`(기본 3)개가 되게 만든다. 이미 충분한 열쇠는 건너뛰고, 실행 전에 만들 개수와 예상 비용을 출력하고, `--max`(기본 60)개에서 멈춘다. `--dry-run` 은 출력만 하고 끝낸다. `run_daily.py` 는 그날 만든 카드에 대해 끝에서 30개까지 채운다(실패해도 하루 작업은 실패로 남기지 않는다).
- **비용 여유분:** 미리 채우기(스크립트·뒤에서 채우기·run_daily)는 이번 달 누적 비용이 월 한도(`LLM_MONTHLY_LIMIT_USD`)의 70%(`FILL_BUDGET_SHARE`)를 넘으면 조용히 멈춘다. 한도 끝까지 쓰면 실제 튜터와 판단 채점까지 멈추기 때문이다. 사용자가 기다리는 출제(안 푼 문제가 없을 때)는 지금처럼 월 한도만 따른다.
- **문제 보기·끄기:** `python -m tutor.bank list [--concept 이름] [--unreviewed] [--inactive]` 가 id·개념·종류·문제 첫 줄·정답을 보여 준다. 틀린 문제는 `python -m tutor.bank off 12 15` 로 끈다(`on` 으로 다시 켠다). 훑어본 문제는 `reviewed 12 15` 로 표시한다.
- **출력:** `Quiz` (은행에서 나온 문제는 `extra["bank_id"]` 에 은행 id). `tutor/mastery.py` 가 답을 기록할 때 이 값을 `concept_answers.bank_quiz_id` 에 남긴다.
- **주의할 점:** 은행에 들어간 틀린 문제는 모든 사용자에게 나간다(전에는 한 사람에게 한 번). 채운 뒤 `list --unreviewed` 로 훑어보는 것을 권한다. 개념 설명을 고치면 해시가 달라져 그 개념의 문제가 모두 안 나가므로 다시 채워야 한다. pair·terms 는 개념 이름으로 저장해서 개념 이름을 바꾸면 그 문제는 찾지 못한다. 예상 비용은 `llm_cost_log` 의 tutor_quiz 평균으로 어림한 값이다. 복습(`learner/review.py`)은 아직 은행을 쓰지 않는다(2단계).
- **배포 순서:** ① 운영 DB에 013 적용 ② 코드 배포 ③ 은행 채우기. ②가 ①보다 먼저면 답 기록(`concept_answers` INSERT)이 실패한다(docs/deploy.md).
- **테스트:** `cd worker && python -m pytest tests/test_tutor_bank.py -q` (18개. 실제 PostgreSQL 에 013 까지 적용돼 있어야 하고 끝에 rollback, 없으면 DB 테스트는 건너뛴다. LLM 은 부르지 않는다). 안 푼 문제부터·무작위, 복습에서 푼 것도 제외, 다 풀면 새로 만들고 은행에 들어감, 마지막 문제에서 채우기, 쌍/용어가 다르면 다른 열쇠, 꺼진 문제·옛 설명 문제 제외, 안 훑어본 문제는 나감, 다시 섞어도 채점이 맞음, 은행 id 기록, 여유분·월 한도에서 멈춤, 채우기가 죽어도 하루 작업은 계속.
