package com.moneymate.answer;

import com.fasterxml.jackson.annotation.JsonInclude;
import java.util.List;

/**
 * GET /api/answers/concept-history 의 퀴즈 하나. 개념 단계(튜터)에서 그때 푼 퀴즈를 같은 화면으로 다시 그릴 재료.
 * 이름은 튜터의 quiz·graded 이벤트와 같다 (web types/tutor.ts).
 *
 * @param concept     퀴즈의 개념
 * @param kind        퀴즈 종류 (용어 뜻, 헷갈리는 쌍, 틀린 설명, O/X, 칩 빈칸, 짝 맞추기, 사례 분류)
 * @param content     그때 화면에 보여 준 문제 (보기·칩·사례 순서 그대로)
 * @param answer      내가 낸 답 (content 순서 기준 번호)
 * @param correct     맞았는가
 * @param key         정답 (content 순서 기준). 알 수 없으면 null: 은행에 없는 예전 문제를 틀렸을 때
 * @param explanation 해설 (없으면 빈 글자)
 * @param parts       사례 분류만: 사례마다 맞았는가
 * @param notes       사례 분류만: 사례마다 "왜 이 바구니인지" (예전 문제는 null)
 * @param note        보기 고르기를 틀렸을 때만: 고른 보기가 왜 틀렸는지 (예전 문제는 null)
 */
@JsonInclude(JsonInclude.Include.NON_NULL)
public record ConceptPastQuiz(String concept, String kind, Object content, Object answer, boolean correct,
                              Object key, String explanation, List<Boolean> parts, List<String> notes,
                              String note) {
}
