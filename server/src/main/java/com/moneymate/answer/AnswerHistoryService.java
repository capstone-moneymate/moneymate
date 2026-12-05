package com.moneymate.answer;

import java.time.LocalDate;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import org.springframework.stereotype.Service;
import tools.jackson.core.JacksonException;
import tools.jackson.databind.json.JsonMapper;

/**
 * 탭3 "풀었던 내용 보기" (C). 한 카드에서 내가 낸 답과 채점 결과를 단계별로 돌려준다. DB 읽기만 한다.
 * 날짜(KST)를 주면 그날 마지막 답안, 안 주면 단계마다 가장 최근 답안.
 * 정답·해설은 그 단계에 답을 낸 적이 있을 때만 내려간다 (답을 낼 때 POST /api/answers 가 이미 보여 준 값).
 * 개념 단계(튜터)의 퀴즈는 steps 가 아니라 concept_answers 에 남아서 conceptHistory 로 따로 돌려준다.
 */
@Service
public class AnswerHistoryService {

    private final AnswerHistoryRepository repository;
    private final JsonMapper json = JsonMapper.builder().build();

    public AnswerHistoryService(AnswerHistoryRepository repository) {
        this.repository = repository;
    }

    public List<PastAnswer> history(String userId, long cardId, LocalDate date) {
        return repository.findPastAnswers(userId, cardId, date).stream().map(this::toPast).toList();
    }

    /** 이 카드의 개념 단계에서 푼 퀴즈 (그날 마지막 시도, 푼 순서). 없으면 빈 목록 */
    public List<ConceptPastQuiz> conceptHistory(String userId, long cardId, LocalDate date) {
        return repository.findConceptQuizzes(userId, cardId, date).stream().map(this::toConceptPast).toList();
    }

    /** 보기 고르기 4종류 (튜터 화면 A). 나머지는 칩을 칸에 넣기 (화면 B) */
    private static final Set<String> CHOICE_KINDS = Set.of("용어 뜻", "헷갈리는 쌍", "틀린 설명", "O/X");

    /**
     * 그때 푼 퀴즈를 튜터 채점(graded)과 같은 모양으로. 은행 문제는 낼 때 보기·칩·사례 순서를 섞고(worker tutor/quiz.py shuffle)
     * 사례를 줄이기도 해서(fit_cases), 은행의 정답 번호를 글자로 찾아 그때 화면 순서로 옮긴다.
     * 은행에 없거나 글자가 안 맞으면 정답을 모른다: 맞혔으면 낸 답이 정답, 틀렸으면 정답 없이(null) 보낸다.
     */
    ConceptPastQuiz toConceptPast(ConceptPastRow r) {
        Map<String, Object> shown = readMap(r.quizJson());
        Object answer = readAny(r.answerJson());
        Map<String, Object> bank = readMap(r.bankContentJson());
        Object bankKey = readAny(r.bankKeyJson());
        List<?> bankNotes = readAny(r.bankNotesJson()) instanceof List<?> l ? l : null;
        String kind = r.kind();

        Object key = null;
        List<String> notes = null;    // 그때 화면 순서의 보기별·사례별 설명
        if (!bank.isEmpty()) {
            if (CHOICE_KINDS.contains(kind)) {
                List<?> opts = list(shown.get("options"));
                List<?> bankOpts = list(bank.get("options"));
                key = moved(opts, bankOpts, bankKey);
                notes = reordered(opts, bankOpts, bankNotes);
            } else if ("칩 빈칸".equals(kind)) {
                List<?> chips = list(shown.get("chips"));
                List<?> bankChips = list(bank.get("chips"));
                key = eachMoved(list(bankKey), k -> moved(chips, bankChips, k));
            } else if ("짝 맞추기".equals(kind)) {
                // 용어마다 뜻 번호. 용어를 은행에서 찾아 그 용어의 정답 뜻을 글자로 옮긴다
                List<?> terms = list(shown.get("terms"));
                List<?> meanings = list(shown.get("meanings"));
                List<?> bankTerms = list(bank.get("terms"));
                List<?> bankMeanings = list(bank.get("meanings"));
                key = eachMoved(terms, t -> moved(meanings, bankMeanings, at(list(bankKey), bankTerms.indexOf(t))));
            } else if ("사례 분류".equals(kind)) {
                // 사례마다 바구니 번호. 사례를 은행에서 찾아 그 사례의 바구니를 글자로 옮긴다
                List<?> cases = list(shown.get("cases"));
                List<?> baskets = list(shown.get("baskets"));
                List<?> bankCases = list(bank.get("cases"));
                List<?> bankBaskets = list(bank.get("baskets"));
                key = eachMoved(cases, c -> moved(baskets, bankBaskets, at(list(bankKey), bankCases.indexOf(c))));
                notes = reordered(cases, bankCases, bankNotes);
            }
        }
        if (key == null && r.isCorrect()) {
            key = answer;
        }
        String explanation = r.bankExplanation() == null ? "" : r.bankExplanation();

        // 사례 분류는 사례마다 맞음·틀림과 이유, 보기 고르기는 틀렸을 때 고른 보기의 설명 하나 (튜터 graded 와 같다)
        List<Boolean> parts = null;
        String note = null;
        if ("사례 분류".equals(kind)) {
            if (key instanceof List<?> k && answer instanceof List<?> a && k.size() == a.size()) {
                parts = new ArrayList<>();
                for (int i = 0; i < a.size(); i++) {
                    parts.add(Objects.equals(a.get(i), k.get(i)));
                }
            }
        } else {
            if (!r.isCorrect() && at(notes, answer) instanceof String n && !n.isBlank()) {
                note = n;
            }
            notes = null;
        }
        return new ConceptPastQuiz(r.concept(), kind, shown, answer, r.isCorrect(), key, explanation, parts, notes,
                note);
    }

    /** 은행 순서 번호 bankIndex 가 가리키는 글자를 shown 에서 찾은 번호. 못 찾으면 null */
    private static Integer moved(List<?> shown, List<?> bank, Object bankIndex) {
        Object text = at(bank, bankIndex);
        int i = text == null ? -1 : shown.indexOf(text);
        return i < 0 ? null : i;
    }

    /** 칸마다 정답 번호. 하나라도 못 찾으면 null (정답을 모른다) */
    private static List<Integer> eachMoved(List<?> slots, java.util.function.Function<Object, Integer> find) {
        if (slots.isEmpty()) {
            return null;
        }
        List<Integer> out = new ArrayList<>();
        for (Object s : slots) {
            Integer k = find.apply(s);
            if (k == null) {
                return null;
            }
            out.add(k);
        }
        return out;
    }

    /** 은행 순서의 설명 목록을 shown 순서로. 수가 안 맞거나 못 찾는 칸이 있으면 null (예전 문제) */
    private static List<String> reordered(List<?> shown, List<?> bank, List<?> bankNotes) {
        if (bankNotes == null || bankNotes.size() != bank.size() || shown.isEmpty()) {
            return null;
        }
        List<String> out = new ArrayList<>();
        for (Object s : shown) {
            int b = bank.indexOf(s);
            if (b < 0) {
                return null;
            }
            out.add(bankNotes.get(b) instanceof String n ? n : "");
        }
        return out;
    }

    private static Object at(List<?> xs, Object index) {
        return xs != null && index instanceof Integer i && i >= 0 && i < xs.size() ? xs.get(i) : null;
    }

    private static List<?> list(Object o) {
        return o instanceof List<?> l ? l : List.of();
    }

    PastAnswer toPast(PastAnswerRow r) {
        String stepId = String.valueOf(r.stepId());
        Map<String, Object> saved = readMap(r.answerJson());
        Map<String, Object> input = new LinkedHashMap<>();
        input.put("kind", r.kind());
        if ("judgement".equals(r.kind())) {
            input.put("choice", saved.get("choice"));
            input.put("reason", saved.get("text"));
            return new PastAnswer(stepId, input,
                    new PastAnswer.Result(stepId, r.isCorrect(), null, null, grade(r)));
        }
        if ("causal_order".equals(r.kind())) {
            input.put("order", saved.get("order"));
        } else {
            input.put("optionIndex", saved.get("option_index"));
        }
        Map<String, Object> key = readMap(r.keyJson());
        String explanation = key.get("explanation") instanceof String s ? s : null;
        return new PastAnswer(stepId, input,
                new PastAnswer.Result(stepId, r.isCorrect(), explanation, key.get("correct"), null));
    }

    /** 저장된 판단 채점을 /api/judgement 응답(JudgementGrade) 모양으로. 점수가 없으면 채점 못 한 답안 */
    private Map<String, Object> grade(PastAnswerRow r) {
        Map<String, Object> stored = readMap(r.feedbackJson());
        Map<String, Object> g = new LinkedHashMap<>();
        g.put("score", r.score());
        g.put("correct", r.isCorrect());
        g.put("rubric", r.rubricJson() == null ? null : readMap(r.rubricJson()));
        g.put("reasons", stored.get("reasons") instanceof Map<?, ?> m ? m : Map.of());
        g.put("grader", "llm".equals(r.gradedBy()) ? "claude" : "rule".equals(r.gradedBy()) ? "rule" : null);
        g.put("reused", false);
        g.put("message", r.score() == null ? "이 답안은 채점하지 못했어요." : null);
        g.put("feedback", stored.get("feedback"));
        return g;
    }

    private Object readAny(String text) {
        if (text == null || text.isBlank()) {
            return null;
        }
        try {
            return json.readValue(text, Object.class);
        } catch (JacksonException e) {
            return null;
        }
    }

    @SuppressWarnings("unchecked")
    private Map<String, Object> readMap(String text) {
        if (text == null || text.isBlank()) {
            return Map.of();
        }
        try {
            return json.readValue(text, Object.class) instanceof Map<?, ?> m ? (Map<String, Object>) m : Map.of();
        } catch (JacksonException e) {
            return Map.of();
        }
    }
}
