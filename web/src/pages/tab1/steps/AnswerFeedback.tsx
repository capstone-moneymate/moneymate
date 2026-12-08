import { DEMO } from '@/lib/demo'
import type { AnswerResult } from '@/types/card'
import { MasteryBar, type MasteryChange } from '@/pages/tab1/steps/MasteryBar'

interface AnswerFeedbackProps {
  result: AnswerResult
  /** 틀렸을 때 보여 줄 정답 문장 */
  correctText?: string
  /** 틀렸을 때 고른 보기가 왜 틀렸는지 한 문장 (튜터 보기 고르기, #344) */
  wrongNote?: string
  /** 이 답으로 바뀐 알 확률. 시연 모드(?demo=1)에서만 보여 준다 (#383) */
  mastery?: MasteryChange
}

/**
 * 코드 채점 단계(퀴즈·인과 순서·차트)의 맞음·틀림 + 해설.
 * 학습 화면 아래에서 올라오는 색 칸(StepFrame 의 feedback) 안에 들어간다 (UI 시안 app.html 의 .verdict·.why)
 */
export const AnswerFeedback = ({
  result,
  correctText,
  wrongNote,
  mastery,
}: AnswerFeedbackProps) => {
  const ok = result.isCorrect === true
  // 차트 문제 해설 끝의 "계산: …" 줄은 코드가 붙인 계산식이라 따로 한 줄로 보여 준다 (#327)
  const [why, calc] = (result.explanation ?? '').split(/\n(?=계산:)/)
  return (
    <div role="status">
      <p className="mm-verdict">
        <VerdictIcon ok={ok} />
        {ok ? '정답이에요!' : '아쉬워요'}
      </p>
      <p className="mm-why">
        {!ok && correctText && (
          <>
            <b>정답: {correctText}</b>
            <br />
          </>
        )}
        {/* 틀렸을 때 고른 보기가 왜 틀렸는지 한 문장을 해설 뒤에 이어 붙인다 (같은 글자, #344) */}
        {!ok && wrongNote ? `${why} ${wrongNote}` : why}
        {calc && <span className="mt-1.5 block text-[13.5px] font-bold opacity-80">{calc}</span>}
      </p>
      {DEMO && mastery && <MasteryBar {...mastery} />}
    </div>
  )
}

/** 동그라미 안의 ✓(맞음) / ×(틀림). 색은 글자색을 따른다 */
export const VerdictIcon = ({ ok }: { ok: boolean }) => (
  <svg viewBox="0 0 30 30" aria-hidden>
    <circle cx="15" cy="15" r="15" fill="currentColor" />
    <path
      d={ok ? 'M9 15.5l4 4 8-9' : 'M10 10l10 10M20 10L10 20'}
      fill="none"
      stroke="#fff"
      strokeWidth="3"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
  </svg>
)

/** 풀었던 내용 보기에서 그날 이 문제를 안 풀었을 때 */
export const NotAnswered = () => (
  <p role="status" className="mm-ctx text-sub text-sm">
    이 날은 이 문제를 풀지 않았어요.
  </p>
)
