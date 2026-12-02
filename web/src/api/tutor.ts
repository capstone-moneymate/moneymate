import { useMutation, useQuery } from '@tanstack/react-query'
import { apiClient, USE_MOCK } from '@/api/client'
import { mockTutorAnswer, mockTutorGet, mockTutorStart } from '@/api/mocks/tutor'
import { getUserId } from '@/lib/userId'
import type { AnswerMeta } from '@/types/card'
import type { TutorAnswer, TutorState } from '@/types/tutor'

/**
 * 개념 단계 튜터 API (server tutor 패키지 → 채점 서버 /tutor, docs/modules/tutor_server_api.md).
 * VITE_USE_MOCK 이 'false' 가 아니면 목 데이터.
 * - 시작: POST /api/tutor/start {userId, cardId} → 첫 퀴즈(또는 끝)까지의 이벤트
 * - 답:   POST /api/tutor/{sessionId}/answer {userId, answer, confidence, responseMs, answerChanges}
 *         → 채점(graded) + 다음 퀴즈(또는 끝)까지의 새 이벤트
 * - 상태: GET /api/tutor/{sessionId}?userId= → 지금까지의 이벤트 전부. 답의 응답을 못 받았을 때 서버가 그 답을
 *         받았는지 맞춰 보는 데 쓴다 (다시 내면 다음 문제로 채점될 수 있어서, #243 리뷰)
 * 실패: 채점 서버가 꺼졌거나 시간 초과 503, 없는 카드·세션 404. 그러면 화면은 기존 개념 설명으로 넘어간다.
 */

/** 튜터가 한 요청에 모델을 여러 번 부르고 퀴즈도 만든다. Spring 이 채점 서버를 90초 기다리므로 그보다 길게 둔다 */
const TUTOR_TIMEOUT_MS = 100_000

const startTutor = async (cardId: string): Promise<TutorState> => {
  if (USE_MOCK) return mockTutorStart(cardId)
  const { data } = await apiClient.post<TutorState>(
    '/api/tutor/start',
    { userId: getUserId(), cardId: Number(cardId) },
    { timeout: TUTOR_TIMEOUT_MS },
  )
  return data
}

const answerTutor = async ({
  sessionId,
  answer,
  meta,
}: {
  sessionId: string
  answer: TutorAnswer
  meta: AnswerMeta
}): Promise<TutorState> => {
  if (USE_MOCK) return mockTutorAnswer(sessionId, answer)
  const { data } = await apiClient.post<TutorState>(
    `/api/tutor/${encodeURIComponent(sessionId)}/answer`,
    { userId: getUserId(), answer, ...meta },
    { timeout: TUTOR_TIMEOUT_MS },
  )
  return data
}

/**
 * 미리 시작해 둔 세션 (카드뉴스 화면이 연다). 카드뉴스를 읽는 동안 튜터가 첫 문제를 고르게 해서
 * 개념 단계에 들어섰을 때 기다리지 않게 한다. 튜터가 보는 지식 상태는 카드뉴스를 읽는 동안 바뀌지 않아서 고르는 문제는 같다.
 * 한 번 쓰면 지운다(개념 단계가 가져간다). 카드뉴스를 다시 열어도 PREFETCH_TTL_MS 안이면 새로 시작하지 않는다 (모델 비용).
 */
const PREFETCH_TTL_MS = 30 * 60_000
const prefetched = new Map<string, { at: number; promise: Promise<TutorState> }>()
const prefetchKey = (cardId: string) => `${getUserId()}:${cardId}`

export const prefetchTutor = (cardId: string): void => {
  const key = prefetchKey(cardId)
  const hit = prefetched.get(key)
  if (hit && Date.now() - hit.at < PREFETCH_TTL_MS) return
  const promise = startTutor(cardId)
  // 실패한 것은 남겨 두지 않는다 (개념 단계가 새로 시작한다). catch 를 붙여 처리 안 된 오류 경고도 막는다
  promise.catch(() => {
    if (prefetched.get(key)?.promise === promise) prefetched.delete(key)
  })
  prefetched.set(key, { at: Date.now(), promise })
}

/**
 * 미리 시작해 둔 세션이 있으면 가져가고(지운다), 없거나 그게 실패했으면 지금 시작한다.
 * 가져간 뒤 상태(GET)를 한 번 부른다. 서버는 이것으로 "화면이 개념 단계에 들어왔다"를 알고, 사용자가 첫 문제를 푸는 동안
 * 다음 문제를 미리 준비한다 (worker tutor/speculate.py). 카드뉴스만 보고 나간 세션에는 그 비용을 쓰지 않으려는 것이다.
 * 응답은 쓰지 않고, 실패해도 그대로 간다 (그때는 답을 낸 뒤 전처럼 준비한다)
 */
const takeOrStartTutor = async (cardId: string): Promise<TutorState> => {
  const key = prefetchKey(cardId)
  const hit = prefetched.get(key)
  prefetched.delete(key)
  const state =
    !hit || Date.now() - hit.at >= PREFETCH_TTL_MS
      ? await startTutor(cardId)
      : await hit.promise.catch(() => startTutor(cardId))
  if (state.status === 'waiting') void fetchTutor(state.sessionId).catch(() => {})
  return state
}

/** 세션의 지금 상태 (이벤트 전부). 화면이 필요할 때만 직접 부른다 */
export const fetchTutor = async (sessionId: string): Promise<TutorState> => {
  if (USE_MOCK) return mockTutorGet(sessionId)
  const { data } = await apiClient.get<TutorState>(`/api/tutor/${encodeURIComponent(sessionId)}`, {
    params: { userId: getUserId() },
  })
  return data
}

/**
 * 카드의 개념 단계 세션을 연다. 다시 부르면 세션을 또 만들고 모델 비용이 들어서
 * 저절로 다시 부르지 않고(retry·포커스 갱신 끔), 화면을 떠나면 버린다(gcTime 0).
 * 카드뉴스 화면이 미리 시작해 둔 세션(prefetchTutor)이 있으면 그것을 이어받는다.
 */
export const useTutorStart = (cardId: string) => {
  return useQuery({
    queryKey: ['tutor', 'start', cardId],
    queryFn: () => takeOrStartTutor(cardId),
    staleTime: Infinity,
    gcTime: 0,
    retry: false,
    refetchOnWindowFocus: false,
  })
}

export const useTutorAnswer = () => {
  return useMutation({ mutationFn: answerTutor })
}
