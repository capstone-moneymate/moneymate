package com.moneymate.answer;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

import java.time.LocalDate;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;

/** AnswerHistoryService 테스트. DB 줄을 화면이 쓰는 답·채점 결과 모양으로 바꾸는지 손으로 확인한다. */
class AnswerHistoryServiceTest {

    static final String USER = "11111111-2222-3333-4444-555555555555";
    static final LocalDate DAY = LocalDate.of(2026, 11, 20);

    final AnswerHistoryRepository repo = mock(AnswerHistoryRepository.class);
    final AnswerHistoryService service = new AnswerHistoryService(repo);

    @Test
    void quizKeepsPickedOptionAndAnswerKey() {
        when(repo.findPastAnswers(USER, 7L, DAY)).thenReturn(List.of(new PastAnswerRow(
                31, "quiz", "{\"kind\": \"quiz\", \"option_index\": 1}", false, null, null, null, "code",
                "{\"correct\": 2, \"explanation\": \"동결은 그대로 둔다는 뜻\"}")));

        PastAnswer p = service.history(USER, 7L, DAY).get(0);

        assertThat(p.stepId()).isEqualTo("31");
        assertThat(p.input()).containsEntry("kind", "quiz").containsEntry("optionIndex", 1);
        assertThat(p.result()).isEqualTo(new PastAnswer.Result("31", false, "동결은 그대로 둔다는 뜻", 2, null));
    }

    @Test
    void causalOrderKeepsOrderAndCorrectPath() {
        when(repo.findPastAnswers(USER, 7L, null)).thenReturn(List.of(new PastAnswerRow(
                32, "causal_order", "{\"kind\": \"causal_order\", \"order\": [\"b\", \"a\"]}", false, null, null,
                null, "code", "{\"correct\": [\"a\", \"b\"]}")));

        PastAnswer p = service.history(USER, 7L, null).get(0);

        assertThat(p.input()).containsEntry("order", List.of("b", "a"));
        assertThat(p.result().correct()).isEqualTo(List.of("a", "b"));
        assertThat(p.result().explanation()).isNull();
    }

    @Test
    void judgementBecomesGradeWithFeedback() {
        when(repo.findPastAnswers(USER, 7L, DAY)).thenReturn(List.of(new PastAnswerRow(
                33, "judgement", "{\"choice\": \"지켜본다\", \"text\": \"금리가 그대로라서\"}", true, 67,
                "{\"evidence\": 2, \"reasoning\": 3, \"rebuttal\": 1}",
                "{\"feedback\": {\"good\": \"좋아요\"}, \"reasons\": {\"reasoning\": \"연결이 맞아요\"}}", "llm",
                null)));

        PastAnswer p = service.history(USER, 7L, DAY).get(0);

        assertThat(p.input()).containsEntry("choice", "지켜본다").containsEntry("reason", "금리가 그대로라서");
        Map<String, Object> g = p.result().grade();
        assertThat(g).containsEntry("score", 67).containsEntry("correct", true)
                .containsEntry("grader", "claude").containsEntry("message", null);
        assertThat(g.get("rubric")).isEqualTo(Map.of("evidence", 2, "reasoning", 3, "rebuttal", 1));
        assertThat(g.get("feedback")).isEqualTo(Map.of("good", "좋아요"));
        assertThat(g.get("reasons")).isEqualTo(Map.of("reasoning", "연결이 맞아요"));
    }

    @Test
    void ungradedJudgementHasMessage() {
        when(repo.findPastAnswers(USER, 7L, DAY)).thenReturn(List.of(new PastAnswerRow(
                33, "judgement", "{\"choice\": \"지켜본다\", \"text\": \"이유\"}", null, null, null, null, null,
                null)));

        Map<String, Object> g = service.history(USER, 7L, DAY).get(0).result().grade();

        assertThat(g).containsEntry("score", null).containsEntry("grader", null)
                .containsEntry("message", "이 답안은 채점하지 못했어요.");
        assertThat(g.get("reasons")).isEqualTo(Map.of());
    }

    @Test
    void noAnswersGivesEmptyList() {
        when(repo.findPastAnswers(USER, 7L, DAY)).thenReturn(List.of());
        assertThat(service.history(USER, 7L, DAY)).isEmpty();
    }

    // --- 개념 단계(튜터) 퀴즈: 은행 순서의 정답을 그때 화면 순서로 옮기는지 손으로 확인한다 ---

    static ConceptPastRow concept(String kind, String quiz, String answer, boolean correct, String bank,
                                  String bankKey, String bankNotes) {
        return new ConceptPastRow("자사주 소각", kind, quiz, answer, correct, bank, bankKey, "해설", bankNotes);
    }

    @Test
    void choiceKeyAndWrongNoteFollowShuffledOptions() {
        // 은행: [가, 나, 다], 정답 0(가). 화면은 [다, 가, 나] 로 섞여 정답은 1. 고른 0(다)의 설명은 은행 2번 설명
        when(repo.findConceptQuizzes(USER, 7L, DAY)).thenReturn(List.of(concept("용어 뜻",
                "{\"question\": \"뜻은?\", \"options\": [\"다\", \"가\", \"나\"]}", "0", false,
                "{\"question\": \"뜻은?\", \"options\": [\"가\", \"나\", \"다\"]}", "0",
                "[\"\", \"나는 아니다\", \"다는 아니다\"]")));

        ConceptPastQuiz q = service.conceptHistory(USER, 7L, DAY).get(0);

        assertThat(q.key()).isEqualTo(1);
        assertThat(q.answer()).isEqualTo(0);
        assertThat(q.correct()).isFalse();
        assertThat(q.note()).isEqualTo("다는 아니다");
        assertThat(q.notes()).isNull();
        assertThat(q.explanation()).isEqualTo("해설");
        assertThat(q.content()).isEqualTo(Map.of("question", "뜻은?", "options", List.of("다", "가", "나")));
    }

    @Test
    void chipBlankKeyFollowsShuffledChips() {
        // 은행 칩 [A, B, C, D], 정답 [0, 2] = A, C. 화면 칩 [C, D, A, B] → 정답 [2, 0]
        when(repo.findConceptQuizzes(USER, 7L, DAY)).thenReturn(List.of(concept("칩 빈칸",
                "{\"sentence\": \"___ 와 ___\", \"chips\": [\"C\", \"D\", \"A\", \"B\"]}", "[2, 0]", true,
                "{\"sentence\": \"___ 와 ___\", \"chips\": [\"A\", \"B\", \"C\", \"D\"]}", "[0, 2]", null)));

        ConceptPastQuiz q = service.conceptHistory(USER, 7L, DAY).get(0);

        assertThat(q.key()).isEqualTo(List.of(2, 0));
        assertThat(q.note()).isNull();
    }

    @Test
    void matchKeyFindsMeaningOfEachTerm() {
        when(repo.findConceptQuizzes(USER, 7L, DAY)).thenReturn(List.of(concept("짝 맞추기",
                "{\"terms\": [\"t1\", \"t2\"], \"meanings\": [\"m1\", \"m2\"]}", "[1, 0]", false,
                "{\"terms\": [\"t1\", \"t2\"], \"meanings\": [\"m1\", \"m2\"]}", "[0, 1]", null)));

        assertThat(service.conceptHistory(USER, 7L, DAY).get(0).key()).isEqualTo(List.of(0, 1));
    }

    @Test
    void sortKeyNotesAndPartsFollowShuffledAndTrimmedCases() {
        // 은행 사례 4개 [c1..c4] → 바구니 [0, 1, 0, 1], 이유 [r1..r4]. 화면은 c4, c1, c3 (하나 빠지고 섞임)
        // 정답 [1, 0, 0], 낸 답 [1, 1, 0] → 사례마다 [맞음, 틀림, 맞음]
        when(repo.findConceptQuizzes(USER, 7L, DAY)).thenReturn(List.of(concept("사례 분류",
                "{\"baskets\": [\"해당\", \"아님\"], \"cases\": [\"c4\", \"c1\", \"c3\"]}", "[1, 1, 0]", false,
                "{\"baskets\": [\"해당\", \"아님\"], \"cases\": [\"c1\", \"c2\", \"c3\", \"c4\"]}",
                "[0, 1, 0, 1]", "[\"r1\", \"r2\", \"r3\", \"r4\"]")));

        ConceptPastQuiz q = service.conceptHistory(USER, 7L, DAY).get(0);

        assertThat(q.key()).isEqualTo(List.of(1, 0, 0));
        assertThat(q.parts()).containsExactly(true, false, true);
        assertThat(q.notes()).containsExactly("r4", "r1", "r3");
    }

    @Test
    void withoutBankKeyIsAnswerWhenRightAndUnknownWhenWrong() {
        String quiz = "{\"statement\": \"맞나?\", \"options\": [\"O\", \"X\"]}";
        when(repo.findConceptQuizzes(USER, 7L, DAY)).thenReturn(List.of(
                new ConceptPastRow("자사주 소각", "O/X", quiz, "0", true, null, null, null, null),
                new ConceptPastRow("자사주 소각", "O/X", quiz, "1", false, null, null, null, null)));

        List<ConceptPastQuiz> qs = service.conceptHistory(USER, 7L, DAY);

        assertThat(qs.get(0).key()).isEqualTo(0);
        assertThat(qs.get(1).key()).isNull();
        assertThat(qs.get(1).explanation()).isEmpty();
    }

    @Test
    void bankWithDifferentTextLeavesKeyUnknown() {
        // 같은 문제 글로 묶인 다른 은행 줄이라 보기 글자가 다르다: 엉뚱한 정답을 내지 않는다
        when(repo.findConceptQuizzes(USER, 7L, DAY)).thenReturn(List.of(concept("용어 뜻",
                "{\"question\": \"뜻은?\", \"options\": [\"가\", \"나\"]}", "0", false,
                "{\"question\": \"뜻은?\", \"options\": [\"라\", \"마\"]}", "0", null)));

        assertThat(service.conceptHistory(USER, 7L, DAY).get(0).key()).isNull();
    }
}
