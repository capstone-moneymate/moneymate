package com.moneymate.answer;

/**
 * 지난 개념 퀴즈 답 한 줄 (concept_answers + 문제 은행 quiz_bank). 탭3 "풀었던 내용 보기"의 개념 단계 재료.
 *
 * @param concept          concept_nodes.label (퀴즈의 개념)
 * @param kind             concept_answers.quiz_kind (튜터 퀴즈 7종류 이름)
 * @param quizJson         concept_answers.quiz (화면에 보여 준 문제, 섞은 뒤 순서. 정답 없음)
 * @param answerJson       concept_answers.answer (낸 답: 보기 번호, 또는 칸 순서대로 칩·뜻·바구니 번호)
 * @param isCorrect        concept_answers.is_correct
 * @param bankContentJson  quiz_bank.content (은행에 넣은 순서. 은행 문제가 아니면 null)
 * @param bankKeyJson      quiz_bank.answer_key (은행 순서 기준 정답)
 * @param bankExplanation  quiz_bank.explanation
 * @param bankNotesJson    quiz_bank.answer_notes (보기마다 오답 설명 또는 사례마다 이유, 은행 순서. 없으면 null)
 */
public record ConceptPastRow(String concept, String kind, String quizJson, String answerJson, boolean isCorrect,
                             String bankContentJson, String bankKeyJson, String bankExplanation,
                             String bankNotesJson) {
}
