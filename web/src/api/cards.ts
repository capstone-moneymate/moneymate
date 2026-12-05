import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import axios from 'axios'
import { apiClient, DailyLimitError, USE_MOCK } from '@/api/client'
import { answerMocks, cardDetailMocks } from '@/api/mocks/cardDetail'
import { mockJudgement } from '@/api/mocks/judgement'
import { pastAnswerMocks } from '@/api/mocks/pastAnswers'
import { mockConceptHistory } from '@/api/mocks/tutor'
import { NEWS_HOME_KEY } from '@/api/news'
import { getUserId } from '@/lib/userId'
import type {
  AnswerInput,
  AnswerMeta,
  AnswerResult,
  CardDetail,
  JudgementGrade,
  PastAnswer,
} from '@/types/card'
import type { ConceptPastQuiz } from '@/types/tutor'

/**
 * 카드 한 건(카드뉴스 + 단계): C의 GET /api/cards/{id} (docs/modules/news_api.md).
 * 정답은 서버가 내려보내지 않는다. VITE_USE_MOCK 이 'false' 가 아니면 목 데이터.
 */
const fetchCard = async (cardId: string): Promise<CardDetail> => {
  if (!USE_MOCK) {
    const { data } = await apiClient.get<CardDetail>(`/api/cards/${encodeURIComponent(cardId)}`)
    return data
  }
  const card = cardDetailMocks[cardId]
  if (!card) throw new Error(`카드를 찾을 수 없어요: ${cardId}`)
  return card
}

export const useCard = (cardId: string) => {
  return useQuery({ queryKey: ['cards', cardId], queryFn: () => fetchCard(cardId) })
}

type JudgementAnswer = Extract<AnswerInput, { kind: 'judgement' }>

/**
 * 판단 채점 요청만 기다리는 시간(ms). Spring 이 채점 서버를 최대 33초(연결 3초 + 응답
 * JUDGE_API_TIMEOUT_SECONDS 기본 30초) 기다린 뒤 결과나 고정 문구를 주므로, 그보다 길게 둔다.
 * 기본 10초면 Claude 채점이 길 때 화면만 먼저 실패해 같은 답을 다시 내게 된다 (#72 리뷰).
 */
const JUDGEMENT_TIMEOUT_MS = 40_000

/** 판단해보기 근거 채점: A의 POST /api/judgement (docs/modules/judgement_api.md) */
const submitJudgement = async (
  stepId: string,
  answer: JudgementAnswer,
): Promise<JudgementGrade> => {
  if (USE_MOCK) return mockJudgement(stepId, answer.reason)
  try {
    const { data } = await apiClient.post<JudgementGrade>(
      '/api/judgement',
      {
        userId: getUserId(),
        stepId: Number(stepId),
        choice: answer.choice, // 채점하지 않고 저장만 한다
        answer: answer.reason,
      },
      { timeout: JUDGEMENT_TIMEOUT_MS },
    )
    return data
  } catch (e) {
    if (axios.isAxiosError<{ message?: string }>(e) && e.response?.status === 429) {
      throw new DailyLimitError(e.response.data?.message ?? '오늘 판단 채점 횟수를 다 썼어요.')
    }
    throw e
  }
}

/**
 * 답안 제출.
 * - 판단해보기: A의 /api/judgement (루브릭 채점). VITE_USE_MOCK 이 'false' 가 아니면 목 채점
 * - 퀴즈·인과 순서·차트: C의 /api/answers (코드 채점, docs/modules/answers_api.md). 목이면 목 정답
 *   meta(확신·응답 시간·답 변경 횟수)는 채점에 쓰이지 않고 답과 함께 저장된다
 */
const submitAnswer = async ({
  stepId,
  answer,
  meta,
}: {
  stepId: string
  answer: AnswerInput
  meta?: AnswerMeta
}): Promise<AnswerResult> => {
  if (answer.kind === 'judgement') {
    return { stepId, isCorrect: null, grade: await submitJudgement(stepId, answer) }
  }
  if (!USE_MOCK) {
    const { data } = await apiClient.post<AnswerResult>('/api/answers', {
      userId: getUserId(),
      stepId: Number(stepId),
      answer,
      ...meta,
    })
    return data
  }
  const key = answerMocks[stepId]
  if (!key) throw new Error(`정답이 없는 단계예요: ${stepId}`)
  const isCorrect =
    answer.kind === 'causal_order'
      ? JSON.stringify(answer.order) === JSON.stringify(key.correct)
      : answer.optionIndex === key.correct
  return { stepId, isCorrect, explanation: key.explanation, correct: key.correct }
}

/** 답을 내면 홈의 "학습 완료" 표시(completedCardIds)가 바뀔 수 있어 홈을 다시 불러오게 한다. */
export const useSubmitAnswer = () => {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: submitAnswer,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: NEWS_HOME_KEY }),
  })
}

/**
 * 탭3 "풀었던 내용 보기": 이 카드에서 date(KST)에 낸 답과 채점 결과 (C의 GET /api/answers/history).
 * 같은 단계를 그날 여러 번 냈으면 마지막 답. 그날 안 푼 단계는 목록에 없다.
 */
const fetchPastAnswers = async (cardId: string, date: string): Promise<PastAnswer[]> => {
  if (USE_MOCK) return pastAnswerMocks[cardId] ?? []
  const { data } = await apiClient.get<PastAnswer[]>('/api/answers/history', {
    params: { userId: getUserId(), cardId, date },
  })
  return data
}

/** date 가 없으면(평소 풀기) 부르지 않는다. 다시 풀면 기록이 바뀌므로 들어올 때마다 다시 읽는다 */
export const usePastAnswers = (cardId: string, date: string | null) => {
  return useQuery({
    queryKey: ['answers', 'history', cardId, date],
    queryFn: () => fetchPastAnswers(cardId, date ?? ''),
    enabled: date !== null,
    staleTime: 0,
  })
}

/**
 * 탭3 "풀었던 내용 보기"의 개념 단계: 이 카드에서 date(KST)에 튜터로 푼 개념 퀴즈 (C의 GET /api/answers/concept-history).
 * 그날 카드를 여러 번 풀었으면 마지막 시도 것만, 푼 순서. 튜터를 안 거쳤으면(기존 개념 설명) 빈 목록.
 */
const fetchConceptHistory = async (cardId: string, date: string): Promise<ConceptPastQuiz[]> => {
  if (USE_MOCK) return mockConceptHistory()
  const { data } = await apiClient.get<ConceptPastQuiz[]>('/api/answers/concept-history', {
    params: { userId: getUserId(), cardId, date },
  })
  return data
}

/** date 가 없으면(평소 풀기) 부르지 않는다 (usePastAnswers 와 같다) */
export const useConceptHistory = (cardId: string, date: string | null) => {
  return useQuery({
    queryKey: ['answers', 'concept-history', cardId, date],
    queryFn: () => fetchConceptHistory(cardId, date ?? ''),
    enabled: date !== null,
    staleTime: 0,
  })
}
