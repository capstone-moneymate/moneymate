-- 013: 개념 퀴즈 문제 은행 (튜터 개념 단계에서 퀴즈마다 9~10초 기다리는 시간을 줄인다)
--
-- 지금까지 개념 퀴즈는 낼 때마다 LLM 으로 새로 만들었다 (worker/tutor/quiz.py 의 generate: 출제 + 내용 검사).
-- 출제 호출은 사용자 정보를 받지 않으므로(종류·개념·설명·쌍/용어만) 문제 문장은 미리 만들어 두고 꺼내 써도 된다.
-- 어떤 개념을 어떤 종류로 물을지는 그대로 튜터가 정한다 (worker/tutor/bank.py 가 꺼낸다).
--
-- quiz_bank: 문제 하나가 한 줄
--   node_id      어느 개념의 문제인가
--   quiz_kind    퀴즈 종류 (worker/tutor/quiz.py 의 7종류 이름)
--   pair         "헷갈리는 쌍"의 두 개념 이름 [개념, 이웃]. 다른 종류는 NULL
--   terms        "짝 맞추기"의 용어 이름 목록 [개념, 다른 용어 2개]. 카드의 목표 개념에 따라 달라진다. 다른 종류는 NULL
--   variant      꺼낼 때 맞춰 보는 글자: pair 나 terms 를 JSON 으로 쓴 것, 둘 다 없으면 빈 글자.
--                (개념, 종류, variant) 가 같아야 같은 자리에 낼 수 있는 문제다
--   content      화면에 보여 주는 부분 (정답 없음)
--   answer_key   정답. 서버만 본다
--   explanation  답한 뒤 보여 주는 해설
--   guess_p      찍어서 맞힐 확률 (코드 계산)
--   desc_hash    만들 때 쓴 개념 설명의 해시. 개념 설명이 바뀌면 해시가 달라져 예전 문제는 나가지 않는다
--   active       false 면 내지 않는다 (틀린 문제를 사람이 끌 때)
--   reviewed     사람이 훑어봤다는 표시일 뿐이다. false 여도 낸다
-- 노드를 지우면 그 노드의 문제도 함께 지워진다.
--
-- concept_answers.bank_quiz_id: 그 답이 은행의 어느 문제였는가. 이 값으로 "그 사용자가 아직 안 푼 문제"를 고른다.
--   예전 기록과, 은행에 넣지 못한 문제의 답은 NULL. 은행 문제를 지우면 NULL 로 바뀐다 (답 기록은 남는다).
-- 이미 만든 DB에 적용: docker compose exec -T db psql -U moneymate -d moneymate < db/migrations/013_quiz_bank.sql

BEGIN;

CREATE TABLE quiz_bank (
    id           BIGSERIAL PRIMARY KEY,
    node_id      BIGINT  NOT NULL REFERENCES concept_nodes (id) ON DELETE CASCADE,
    quiz_kind    TEXT    NOT NULL,
    pair         JSONB,
    terms        JSONB,
    variant      TEXT    NOT NULL DEFAULT '',
    content      JSONB   NOT NULL,
    answer_key   JSONB   NOT NULL,
    explanation  TEXT    NOT NULL DEFAULT '',
    guess_p      REAL    NOT NULL CHECK (guess_p BETWEEN 0 AND 1),
    desc_hash    TEXT    NOT NULL,
    active       BOOLEAN NOT NULL DEFAULT true,
    reviewed     BOOLEAN NOT NULL DEFAULT false,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_qbank_key ON quiz_bank (node_id, quiz_kind, variant) WHERE active;

ALTER TABLE concept_answers ADD COLUMN bank_quiz_id BIGINT REFERENCES quiz_bank (id) ON DELETE SET NULL;
CREATE INDEX idx_cans_user_bank ON concept_answers (user_id, bank_quiz_id) WHERE bank_quiz_id IS NOT NULL;

COMMIT;
