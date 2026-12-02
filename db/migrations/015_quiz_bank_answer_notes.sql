-- 015: 문제 은행에 답별 설명 칸 (#331)
--   answer_notes  답한 뒤 보여 주는 칸별 설명. 사례 분류는 사례마다 "왜 이 바구니인지" 한 줄 목록 (content.cases 와 같은 순서).
--                 다른 종류와 예전 문제는 NULL (그러면 explanation 만 보여 준다). 서버만 보고 채점 뒤에 내보낸다.
ALTER TABLE quiz_bank ADD COLUMN IF NOT EXISTS answer_notes JSONB;
