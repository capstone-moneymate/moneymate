-- 014: 분석 자료 탭의 진행 기록 (자료마다 시작함 / 다 풀었음)
--
-- 지금까지 분석 자료 탭의 기록은 브라우저(localStorage)에만 있어서, 로그인해도 다른 기기에서는 보이지 않았고
-- 둘러보기에서 로그인으로 넘어가면 사용자 ID 가 바뀌어 사라져 보였다. 서버에 두어 로그인한 계정에 남게 한다.
-- 자료와 문제는 화면에 들어 있는 고정 내용이라(web/src/pages/lab/labData.ts) 서버는 채점하지 않고 결과만 받아 둔다.
--   topic_id     자료 id (labData.ts 의 LAB_TOPICS[].id, 예: a13f, aetf)
--   status       started = 열어 봤다, done = 문제를 다 풀었다. done 인 줄은 started 로 되돌리지 않는다
--   right_count  done 일 때 맞힌 문제 수. started 면 NULL
--   total_count  done 일 때 푼 문제 수. started 면 NULL
--   updated_at   마지막으로 바뀐 시각
-- 한 사용자·한 자료에 한 줄이고, 다시 풀면 그 줄을 덮어쓴다.
-- 이미 만든 DB에 적용: docker compose exec -T db psql -U moneymate -d moneymate < db/migrations/014_lab_progress.sql

BEGIN;

CREATE TABLE lab_progress (
    user_id      UUID    NOT NULL REFERENCES users (id),
    topic_id     TEXT    NOT NULL,
    status       TEXT    NOT NULL CHECK (status IN ('started', 'done')),
    right_count  INTEGER CHECK (right_count >= 0),
    total_count  INTEGER CHECK (total_count >= 0),
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, topic_id),
    CHECK (right_count IS NULL OR total_count IS NULL OR right_count <= total_count)
);

COMMIT;
