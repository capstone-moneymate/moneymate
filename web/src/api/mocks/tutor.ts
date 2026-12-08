import type {
  ConceptPastQuiz,
  TutorAnswer,
  TutorEvent,
  TutorGradedEvent,
  TutorQuizEvent,
  TutorState,
} from '@/types/tutor'

/**
 * 개념 단계 튜터 목 데이터 (가짜 값). 화면 A·B 7종류를 차례로 한 번씩 내고 끝난다.
 * 정답(key)은 서버처럼 퀴즈 이벤트에는 없고, 답을 낸 뒤 graded 에만 담는다.
 */
const SCRIPT: {
  quiz: TutorQuizEvent
  key: number | number[]
  explanation: string
  /** 사례 분류의 사례 이유 (#331), 보기 고르기의 보기마다 오답 설명 (정답 보기는 빈 글자, #344) */
  notes?: string[]
}[] = [
  {
    quiz: {
      type: 'quiz',
      kind: 'O/X',
      concept: '자사주 소각',
      content: {
        statement: '회사가 사들인 자기 주식을 없애면 발행주식 총수가 줄어든다.',
        options: ['O', 'X'],
      },
      guess_p: 0.5,
    },
    key: 0,
    explanation: '소각한 만큼 주식 수가 줄어 한 주가 차지하는 몫이 커져요.',
  },
  {
    quiz: {
      type: 'quiz',
      kind: '용어 뜻',
      concept: '발행주식 총수',
      content: {
        question: "'발행주식 총수'의 뜻으로 맞는 것은?",
        options: [
          '회사가 지금까지 발행해 남아 있는 주식의 전체 수',
          '하루 동안 거래된 주식의 수',
          '대주주가 가진 주식의 수',
        ],
      },
      guess_p: 0.333,
    },
    key: 0,
    explanation: '이미 발행해 남아 있는 주식을 모두 센 수라서, 소각하면 줄고 새로 발행하면 늘어요.',
    notes: [
      '',
      '하루에 거래된 주식 수는 거래량이라 날마다 달라져요.',
      '대주주가 가진 주식은 전체 중 일부만 센 거예요.',
    ],
  },
  {
    quiz: {
      type: 'quiz',
      kind: '헷갈리는 쌍',
      concept: 'PER',
      content: {
        question: '주가를 주당순이익으로 나눈 값은 어느 쪽일까요?',
        options: ['PER', 'PBR'],
      },
      guess_p: 0.5,
    },
    key: 0,
    explanation:
      'PER 은 주가가 한 주가 버는 이익의 몇 배인지 봐서, 주가 ÷ 주당순이익으로 계산해요.',
    notes: ['', 'PBR 은 이익이 아니라 회사가 가진 순자산과 주가를 비교해요.'],
  },
  {
    quiz: {
      type: 'quiz',
      kind: '틀린 설명',
      concept: '자사주 소각',
      content: {
        question: '자사주 소각에 대한 설명 중 틀린 것은?',
        options: [
          '소각하면 발행주식 총수가 줄어든다',
          '주주에게 이익을 돌려주는 방법 중 하나다',
          '소각하면 회사의 매출이 늘어난다',
        ],
      },
      guess_p: 0.333,
    },
    key: 2,
    explanation:
      '소각은 이미 있는 주식을 없애는 일이라 주식 수만 바뀌고, 물건을 판 돈인 매출은 그대로예요.',
    notes: [
      '소각하면 없앤 만큼 전체 주식 수가 줄어서 맞는 설명이에요.',
      '주식 수가 줄면 남은 주주의 몫이 커져서 맞는 설명이에요.',
      '',
    ],
  },
  {
    quiz: {
      type: 'quiz',
      kind: '칩 빈칸',
      concept: '자사주 소각',
      content: {
        sentence: '회사가 ___ 를 사들여 없애면 ___ 가 줄어든다.',
        chips: ['매출', '자기 주식', '발행주식 총수', '부채'],
      },
      guess_p: 0.083,
    },
    key: [1, 2],
    explanation: '사들인 자기 주식을 없애는 것이 소각이에요.',
  },
  {
    quiz: {
      type: 'quiz',
      kind: '짝 맞추기',
      concept: '주당순이익',
      content: {
        terms: ['주당순이익', '발행주식 총수', '자사주 소각'],
        meanings: [
          '순이익을 주식 수로 나눈 값',
          '회사가 발행해 남아 있는 주식의 전체 수',
          '회사가 사들인 자기 주식을 없애는 것',
        ],
      },
      guess_p: 0.167,
    },
    key: [0, 1, 2],
    explanation: '주식 수가 줄면 같은 순이익에서 주당순이익이 커져요.',
  },
  {
    quiz: {
      type: 'quiz',
      kind: '사례 분류',
      concept: '자사주 소각',
      content: {
        baskets: ['주식 수가 줄어든다', '주식 수가 그대로다'],
        cases: [
          '사들인 자기 주식을 없앴다',
          '사들인 자기 주식을 금고에 보관했다',
          '현금 배당을 했다',
        ],
      },
      guess_p: 0.125,
    },
    key: [0, 1, 1],
    explanation: '없앤 경우만 발행주식 총수가 줄어요. 보관한 자사주는 그대로 남아 있어요.',
    notes: [
      '없앤 주식은 더는 세지 않아서 주식 수가 줄어요.',
      '금고에 둔 자사주도 이미 발행된 주식이라 수는 그대로예요.',
      '배당은 이익을 나눠 줄 뿐 주식을 없애지 않아요.',
    ],
  },
]

/** 세션마다 몇 번째 퀴즈까지 왔는지와 지금까지의 이벤트 전부 (GET 이 돌려준다) */
const sessions = new Map<string, { at: number; events: TutorEvent[] }>()

const wait = (ms: number) => new Promise((r) => setTimeout(r, ms))

const state = (sessionId: string, at: number, events: TutorEvent[]): TutorState => ({
  sessionId,
  status: at < SCRIPT.length ? 'waiting' : 'done',
  finishedBy: at < SCRIPT.length ? null : 'go_main',
  targets: ['자사주 소각', '발행주식 총수'],
  quizzes: Math.min(at + 1, SCRIPT.length),
  maxQuizzes: SCRIPT.length,
  events,
})

export const mockTutorStart = async (cardId: string): Promise<TutorState> => {
  await wait(600)
  const sessionId = `mock-${cardId}-${Date.now()}`
  const events: TutorEvent[] = [
    {
      type: 'explain',
      concept: '자사주 소각',
      definition: '회사가 사들여 갖고 있던 자기 회사 주식을 아예 없애 버리는 거예요.',
      detail: '주식 수가 줄어서 남은 주식 1주가 차지하는 몫이 커져요.',
      example: '100만 주 중 10만 주를 소각하면 유통 주식 수가 90만 주로 줄어요.',
    },
    SCRIPT[0].quiz,
  ]
  sessions.set(sessionId, { at: 0, events })
  return state(sessionId, 0, events)
}

export const mockTutorAnswer = async (
  sessionId: string,
  answer: TutorAnswer,
): Promise<TutorState> => {
  await wait(600)
  const saved = sessions.get(sessionId)
  if (saved === undefined || saved.at >= SCRIPT.length) throw new Error('기다리는 퀴즈가 없어요')
  const { at } = saved
  const { quiz, key, explanation, notes } = SCRIPT[at]
  const graded: TutorGradedEvent = {
    type: 'graded',
    concept: quiz.concept,
    kind: quiz.kind,
    correct: JSON.stringify(answer) === JSON.stringify(key),
    key,
    explanation,
  }
  // 시연용 이해도 막대 (가짜 값, #383)
  graded.know = graded.correct ? { before: 0.25, after: 0.58 } : { before: 0.58, after: 0.34 }
  // 사례 분류는 서버처럼 사례마다 맞았는지와 이유를 더 준다 (#331)
  if (quiz.kind === '사례 분류' && Array.isArray(answer) && Array.isArray(key)) {
    graded.parts = key.map((k, i) => answer[i] === k)
    if (notes) graded.notes = notes
  } else if (typeof answer === 'number' && answer !== key && notes?.[answer]) {
    graded.note = notes[answer] // 보기 고르기를 틀리면 고른 보기의 설명 (#344)
  }
  const next: TutorEvent =
    at + 1 < SCRIPT.length ? SCRIPT[at + 1].quiz : { type: 'done', by: 'go_main' }
  sessions.set(sessionId, { at: at + 1, events: [...saved.events, graded, next] })
  return state(sessionId, at + 1, [graded, next])
}

/** GET: 지금까지의 이벤트 전부 */
export const mockTutorGet = async (sessionId: string): Promise<TutorState> => {
  await wait(300)
  const saved = sessions.get(sessionId)
  if (saved === undefined) throw new Error('없는 세션이에요')
  return state(sessionId, saved.at, saved.events)
}

/**
 * 탭3 풀었던 내용 보기의 개념 퀴즈 목 데이터 (가짜 답). SCRIPT 의 퀴즈를 그대로 쓰고,
 * 두 번째(용어 뜻)와 칩 빈칸·사례 분류는 틀린 답으로 둬서 오답 표시도 볼 수 있게 한다
 */
const PAST_ANSWERS: TutorAnswer[] = [0, 1, 0, 2, [2, 1], [0, 1, 2], [0, 0, 1]]

export const mockConceptHistory = (): ConceptPastQuiz[] =>
  SCRIPT.map(({ quiz, key, explanation, notes }, i) => {
    const answer = PAST_ANSWERS[i]
    const past = {
      kind: quiz.kind,
      concept: quiz.concept,
      content: quiz.content,
      answer,
      correct: JSON.stringify(answer) === JSON.stringify(key),
      key,
      explanation,
    } as ConceptPastQuiz
    if (quiz.kind === '사례 분류' && Array.isArray(answer) && Array.isArray(key)) {
      past.parts = key.map((k, j) => answer[j] === k)
      past.notes = notes
    } else if (typeof answer === 'number' && answer !== key && notes?.[answer]) {
      past.note = notes[answer]
    }
    return past
  })
