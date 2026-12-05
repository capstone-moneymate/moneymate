import { useEffect, useState } from 'react'
import axios from 'axios'
import { fetchTutor, useTutorAnswer, useTutorStart } from '@/api/tutor'
import { Mate } from '@/components/Mate'
import { useLearnStore } from '@/store/learnStore'
import type { ConceptStep } from '@/types/card'
import type {
  ConceptPastQuiz,
  TutorAnswer,
  TutorAnswerMeta,
  TutorEvent,
  TutorExplainEvent,
  TutorGradedEvent,
  TutorQuizEvent,
} from '@/types/tutor'
import { CHOICE_KINDS } from '@/types/tutor'
import { VerdictIcon } from '@/pages/tab1/steps/AnswerFeedback'
import { ConceptView } from '@/pages/tab1/steps/ConceptView'
import { StepFrame } from '@/pages/tab1/steps/StepFrame'
import { TutorChipQuiz } from '@/pages/tab1/steps/TutorChipQuiz'
import { TutorChoiceQuiz } from '@/pages/tab1/steps/TutorChoiceQuiz'

interface TutorStepProps {
  cardId: string
  /** 튜터를 못 쓰면(채점 서버 꺼짐, 시간 초과, 목표 개념 없음) 이 개념 설명을 대신 보여 준다 */
  step: ConceptStep
  onNext: () => void
  nextLabel: string | null
}

/**
 * 개념 단계 (추가구현_계획 1-3): 튜터 에이전트가 지식 상태를 보고 설명과 퀴즈를 고른다.
 * 서버가 주는 이벤트(설명 → 퀴즈 → 채점 → … → 끝)를 하나씩 넘겨 보여 준다.
 * 퀴즈는 종류에 따라 화면 A(보기 고르기) 또는 화면 B(칩을 칸에 넣기). 답·확신·시간은 서버가 BKT 에 기록한다.
 * 시작이 실패하거나 목표 개념이 지도에 없으면(no_targets) 기존 개념 설명(ConceptView)으로 대신한다
 */
export const TutorStep = ({ cardId, step, onNext, nextLabel }: TutorStepProps) => {
  const start = useTutorStart(cardId)
  const answer = useTutorAnswer()
  const [more, setMore] = useState<TutorEvent[]>([])
  const [at, setAt] = useState(0)
  // 답을 낸 뒤 응답을 못 받았다(연결 끊김·시간 초과·처리 중): 다시 내기 전에 서버 상태부터 맞춘다
  const [unsure, setUnsure] = useState(false)
  const [syncing, setSyncing] = useState(false)
  const [retryMsg, setRetryMsg] = useState<string | null>(null)
  const [lost, setLost] = useState(false)
  // 서버는 채점 결과를 먼저 주고(status running) 다음 문제는 뒤에서 만든다 (#281). 사용자가 해설을 보는 동안 받아 둔다.
  // 뒤에서 만드는 동안에도 먼저 나온 이벤트(설명)는 오는 대로 화면에 넘긴다
  const [fetchingNext, setFetchingNext] = useState(false)
  const sessionForNext = start.data?.sessionId
  const firstForNext = start.data?.events.length ?? 0
  useEffect(() => {
    if (!fetchingNext || !sessionForNext) return
    let alive = true
    void (async () => {
      for (let i = 0; alive && i < NEXT_TRIES; i++) {
        await wait(NEXT_WAIT_MS)
        if (!alive) return
        try {
          const s = await fetchTutor(sessionForNext)
          if (!alive) return
          const known = s.events.slice(firstForNext)
          if (s.status !== 'running') {
            setMore(known)
            setFetchingNext(false)
            return
          }
          // 아직 다음 문제를 만드는 중이어도, 먼저 나온 설명은 바로 보여 준다 (설명을 읽는 동안 다음 문제가 준비된다).
          // 전에는 다음 문제까지 다 될 때까지 기다려서 설명이 낀 구간이 8~9초였다 (2026-11-30 측정)
          setMore((m) => (known.length > m.length ? known : m))
        } catch (e) {
          if (!alive) return
          if ([404, 503].includes(statusOf(e))) {
            setLost(true)
            setFetchingNext(false)
            return
          }
          // 잠깐 끊긴 것: 다음 차례에 다시 본다
        }
      }
      if (alive) {
        setLost(true) // 너무 오래 걸린다: 개념 단계를 여기서 끝낸다 (푼 기록은 저장돼 있다)
        setFetchingNext(false)
      }
    })()
    return () => {
      alive = false
    }
  }, [fetchingNext, sessionForNext, firstForNext])

  // 목표 개념을 결과 화면의 배운 개념 해시태그로 넘긴다 (#328)
  const saveTargets = useLearnStore((s) => s.saveTargets)
  const targets = start.data?.targets
  useEffect(() => {
    if (targets?.length) saveTargets(cardId, targets)
  }, [cardId, targets, saveTargets])

  if (start.isPending) return <Waiting text="지금 아는 정도를 보고 첫 문제를 고르는 중이에요…" />
  const fallback = <ConceptView step={step} onNext={onNext} nextLabel={nextLabel} />
  // 시작할 때 모델이 실패하면 서버는 200 에 status 'error' 와 done 을 준다. 그때도 기존 개념 설명 (#243 리뷰)
  if (start.isError || start.data.status === 'error' || start.data.finishedBy === 'no_targets')
    return fallback

  const { sessionId, maxQuizzes } = start.data
  const firstCount = start.data.events.length
  const events = [...start.data.events, ...more]
  // 채점(graded)은 바로 앞 퀴즈 화면이 같이 보여 주므로 건너뛴다
  let here = at
  while (events[here]?.type === 'graded') here += 1
  const event = events[here]
  const quizNo = events.slice(0, here + 1).filter((e) => e.type === 'quiz').length
  const badge = `개념 퀴즈 ${quizNo} / ${maxQuizzes}`

  /**
   * 서버가 그 답을 받았는지 GET 으로 맞춰 본다. 받았으면 서버의 이벤트를 그대로 쓰고(다시 내지 않는다),
   * 아직 처리 중이면 끝날 때까지 기다리고, 안 받았으면 다시 낼 수 있게 한다.
   * 답에는 어느 퀴즈의 답인지가 없어서, 그냥 다시 내면 서버가 다음 퀴즈의 답으로 채점할 수 있다 (#243 리뷰)
   */
  const reconcile = async () => {
    setSyncing(true)
    setRetryMsg(null)
    try {
      let s = await fetchTutor(sessionId)
      for (let i = 0; s.status === 'running' && i < SYNC_TRIES; i++) {
        await wait(SYNC_WAIT_MS)
        s = await fetchTutor(sessionId)
      }
      if (s.status === 'running') {
        setRetryMsg('아직 채점하고 있어요. 잠시 뒤 다시 눌러 주세요.')
        return
      }
      setUnsure(false)
      const known = s.events.slice(firstCount)
      if (known.length > more.length) {
        setMore(known) // 서버는 답을 받았다
        answer.reset()
      } else setRetryMsg('채점하지 못했어요. 다시 눌러 주세요.')
    } catch (e) {
      if ([404, 503].includes(statusOf(e))) setLost(true)
      else setRetryMsg('연결이 불안정해요. 다시 눌러 주세요.')
    } finally {
      setSyncing(false)
    }
  }

  const submit = (value: TutorAnswer, meta: TutorAnswerMeta) => {
    if (unsure) {
      void reconcile() // 앞의 답이 서버에 들어갔는지 모른다: 다시 내지 않고 먼저 맞춘다
      return
    }
    setRetryMsg(null)
    answer.mutate(
      { sessionId, answer: value, meta },
      {
        onSuccess: (s) => {
          setMore((m) => [...m, ...s.events])
          if (s.status === 'running') setFetchingNext(true)
        },
        onError: (e) => {
          const code = statusOf(e)
          if (code === 404) setLost(true)
          else if (code === 400 || code === 422) setRetryMsg('채점하지 못했어요. 다시 눌러 주세요.')
          else {
            // 응답이 없음(연결 끊김·시간 초과), 409(처리 중이거나 이미 받음), 503(채점 서버가 시간을 넘김): 맞춰 본다
            setUnsure(true)
            void reconcile()
          }
        },
      },
    )
  }

  // 세션이 사라졌거나 채점 서버가 꺼졌다: 퀴즈 화면에 머물러도 답을 낼 수 없으니 여기서 끝낸다
  if (lost) return fallbackEnd(onNext)
  // 다음 이벤트가 아직 안 왔다: 답을 내고 다음 문제를 기다리는 중
  if (!event) return <Waiting text="다음 문제를 고르는 중이에요…" />

  if (event.type === 'explain') return <Explain event={event} onNext={() => setAt(here + 1)} />

  if (event.type === 'done') {
    const gradedAll = events.filter((e) => e.type === 'graded')
    return (
      <Done
        targets={start.data.targets}
        solved={gradedAll.length}
        right={gradedAll.filter((e) => e.correct).length}
        onNext={onNext}
        nextLabel={nextLabel}
      />
    )
  }

  // 퀴즈: 바로 다음 이벤트가 채점이면 결과를 표시한다
  const after = events[here + 1]
  const graded = after?.type === 'graded' ? after : undefined
  const shared = {
    badge,
    graded,
    pending: answer.isPending || syncing,
    error: graded ? null : retryMsg,
    onNext: () => setAt(here + 2),
  }
  if (event.type !== 'quiz') return null
  return <QuizScreen key={here} event={event} shared={shared} submit={submit} />
}

/** 서버가 그 답을 받았는지 맞춰 볼 때, 아직 처리 중(running)이면 이만큼 기다렸다 다시 본다 (최대 약 90초) */
const SYNC_TRIES = 30
const SYNC_WAIT_MS = 3_000
const wait = (ms: number) => new Promise((r) => setTimeout(r, ms))

/** 채점 뒤 다음 문제를 받아 올 때: 이만큼 간격으로 서버 상태를 본다 (최대 약 100초, Spring 이 채점 서버를 90초 기다림) */
const NEXT_TRIES = 100
const NEXT_WAIT_MS = 1_000

/** HTTP 상태. 응답 자체가 없으면(연결 끊김·시간 초과) 0 */
const statusOf = (e: unknown) => (axios.isAxiosError(e) ? (e.response?.status ?? 0) : 0)

interface QuizScreenProps {
  event: TutorQuizEvent
  shared: {
    badge: string
    graded?: TutorGradedEvent
    pending: boolean
    error: string | null
    onNext: () => void
  }
  submit: (value: TutorAnswer, meta: TutorAnswerMeta) => void
  /** 탭3 풀었던 내용 보기: 그때 낸 답 (shared.graded 와 함께 온다) */
  answered?: TutorAnswer
}

/** 종류에 따라 화면 A·B. key={here} 로 문제마다 고른 답·시간을 새로 시작한다 */
const QuizScreen = ({ event, shared, submit, answered }: QuizScreenProps) => {
  if (event.kind === '칩 빈칸' || event.kind === '짝 맞추기' || event.kind === '사례 분류') {
    const chipProps = {
      ...shared,
      concept: event.concept,
      onSubmit: submit,
      answered: Array.isArray(answered) ? answered : undefined,
    }
    if (event.kind === '칩 빈칸')
      return <TutorChipQuiz {...chipProps} kind={event.kind} content={event.content} />
    if (event.kind === '짝 맞추기')
      return <TutorChipQuiz {...chipProps} kind={event.kind} content={event.content} />
    return <TutorChipQuiz {...chipProps} kind={event.kind} content={event.content} />
  }
  if (!CHOICE_KINDS.includes(event.kind)) return null
  return (
    <TutorChoiceQuiz
      {...shared}
      kind={event.kind}
      content={event.content}
      onSubmit={submit}
      answered={typeof answered === 'number' ? answered : undefined}
    />
  )
}

interface TutorReviewProps {
  /** 그날 개념 단계에서 푼 퀴즈 (푼 순서, 1개 이상) */
  quizzes: ConceptPastQuiz[]
  onNext: () => void
  nextLabel: string | null
}

/**
 * 탭3 "풀었던 내용 보기"의 개념 단계: 그때 푼 개념 퀴즈를 같은 화면(A·B)으로, 낸 답과 채점 결과를 채운 채 하나씩 보여 준다.
 * 다시 채점하지 않는다. 튜터의 설명(explain)은 기록이 남지 않아 퀴즈만 보여 주고, 끝에 평소처럼 "개념 준비 끝!"을 보여 준다
 */
export const TutorReview = ({ quizzes, onNext, nextLabel }: TutorReviewProps) => {
  const [at, setAt] = useState(0)
  if (at >= quizzes.length) {
    return (
      <Done
        targets={[...new Set(quizzes.map((q) => q.concept))]}
        solved={quizzes.length}
        right={quizzes.filter((q) => q.correct).length}
        onNext={onNext}
        nextLabel={nextLabel}
      />
    )
  }
  const q = quizzes[at]
  const event = {
    type: 'quiz',
    guess_p: 0,
    kind: q.kind,
    concept: q.concept,
    content: q.content,
  } as TutorQuizEvent
  const graded: TutorGradedEvent = {
    type: 'graded',
    concept: q.concept,
    kind: q.kind,
    correct: q.correct,
    key: q.key ?? null,
    explanation: q.explanation,
    parts: q.parts,
    notes: q.notes,
    note: q.note,
  }
  const shared = {
    badge: `개념 퀴즈 ${at + 1} / ${quizzes.length}`,
    graded,
    pending: false,
    error: null,
    onNext: () => setAt(at + 1),
  }
  return <QuizScreen key={at} event={event} shared={shared} submit={() => {}} answered={q.answer} />
}

/** 세션이 사라졌거나(서버 재시작 404) 채점 서버가 꺼졌을 때(503): 개념 단계를 여기서 끝낸다 */
const fallbackEnd = (onNext: () => void) => (
  <StepFrame heading="개념 퀴즈를 이어 가지 못했어요" buttonLabel="다음 단계로" onButton={onNext}>
    <p className="text-sub leading-relaxed font-medium">
      지금까지 푼 기록은 저장됐어요. 다음 단계로 넘어가요.
    </p>
  </StepFrame>
)

/** 튜터가 다음 행동을 고르는 동안: 마스코트가 생각 중 */
const Waiting = ({ text }: { text: string }) => (
  <div className="flex flex-1 flex-col items-center justify-center gap-3 px-5" role="status">
    <Mate mood="think" className="size-24" />
    <p className="mm-chip h-9 px-4 text-sm">{text}</p>
  </div>
)

/**
 * 튜터의 "설명하기": 정의 칸과 예시 칸을 따로 보여 준다.
 * 정의 칸 = 개념 이름(큰 제목) · 정의 1문장(굵게) · 보충 1문장(회색). 예시 칸 = "예를 들면" (비어 있으면 숨긴다)
 */
const Explain = ({ event, onNext }: { event: TutorExplainEvent; onNext: () => void }) => (
  <StepFrame
    badge="개념 설명"
    heading="이것부터 짚고 갈게요"
    mood="hi"
    buttonLabel="알겠어요, 문제로 확인하기"
    onButton={onNext}
  >
    <article className="mm-box mm-concept mt-0">
      <span className="mm-chip gray">정의</span>
      <h3 className="kw">{event.concept}</h3>
      <p className="def">{event.definition}</p>
      {event.detail && (
        <p className="text-sub mt-2 text-[15px] leading-relaxed font-semibold">{event.detail}</p>
      )}
    </article>
    {event.example && (
      <aside className="mm-box mm-fb also px-[18px] py-4">
        <span className="mm-chip butter bg-white">예를 들면</span>
        <p className="mt-2.5 text-[15.5px] leading-relaxed font-semibold">{event.example}</p>
      </aside>
    )}
  </StepFrame>
)

interface DoneProps {
  targets: string[]
  /** 이번에 푼 개념 퀴즈 수와 그중 맞힌 수 (채점 결과를 센 것) */
  solved: number
  right: number
  onNext: () => void
  nextLabel: string | null
}

/** 튜터의 "끝내기": 개념 단계를 마치고 본 문제로 넘어가기 전 한 장 */
const Done = ({ targets, solved, right, onNext, nextLabel }: DoneProps) => (
  <StepFrame buttonLabel={nextLabel ? `${nextLabel} 풀러 가기` : '다음으로'} onButton={onNext}>
    <div className="mm-done-top pt-2">
      <Mate mood="happy" />
      <h2>개념 준비 끝!</h2>
      <p>
        {solved > 0
          ? `개념 퀴즈 ${solved}문제 중 ${right}문제를 맞혔어요.`
          : '이제 본 문제로 넘어가요.'}
      </p>
    </div>
    {targets.length > 0 && (
      <>
        <div className="mm-h-sec">
          <h3>이 카드에서 쓰는 개념</h3>
        </div>
        <ul className="mm-did">
          {targets.map((t) => (
            <li key={t}>
              <VerdictIcon ok />
              <span>{t}</span>
            </li>
          ))}
        </ul>
      </>
    )}
  </StepFrame>
)
