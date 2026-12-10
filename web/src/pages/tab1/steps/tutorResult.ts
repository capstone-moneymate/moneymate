import type { AnswerResult } from '@/types/card'
import type { TutorGradedEvent } from '@/types/tutor'
import type { MasteryChange } from '@/pages/tab1/steps/MasteryBar'

/** 튜터 채점 결과를 간단 퀴즈와 같은 맞음·틀림 + 해설 칸(StepFrame 의 feedback)으로 보여 주려고 모양을 맞춘다 */
export const tutorResult = (graded: TutorGradedEvent): AnswerResult => ({
  stepId: 'tutor',
  isCorrect: graded.correct,
  explanation: graded.explanation,
})

/** 이 답으로 바뀐 알 확률 (이해도 막대, #383). 풀었던 내용 보기에는 없다 */
export const tutorMastery = ({ concept, know }: TutorGradedEvent): MasteryChange | undefined =>
  know && { concept, ...know }
