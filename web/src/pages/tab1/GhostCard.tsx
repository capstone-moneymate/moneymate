import { reviewLabel } from '@/lib/review'
import type { CardDetail } from '@/types/card'
import type { GhostCell, GhostComparison, GhostConceptCell, GhostRow } from '@/types/ghost'

/** 화면에 그리는 한 줄: 단계 이름, 지난번 → 이번 글자, 좋아졌는지 */
interface Line {
  key: string
  label: string
  previous: string
  current: string
  improved: boolean
  best: boolean
}

/**
 * 결과 화면의 고스트 비교 (추가 구현 2-6): 같은 카드를 다시 풀었을 때 지난번과 이번을 나란히 보여 준다.
 * 모양: 위에 숫자 칸(좋아진 단계 · 확실한데 틀림 · 판단 점수) → "좋아졌어요" 큰 카드 → 나머지 단계 목록.
 * 숫자와 "좋아졌다"·"최고 기록" 판단은 서버 값이고(server answer/Ghost), 화면은 그 표시가 붙은 줄을 세고
 * 문장으로 옮기기만 한다. 말투는 사실만 쓴다 ("✓ 맞힘 · 12초").
 * 같은 문제라 기억해서 빨라졌을 수 있다는 점을 아래에 적는다.
 */
export const GhostCard = ({
  card,
  comparison,
}: {
  card: CardDetail
  comparison: GhostComparison
}) => {
  const { previous, current, rows, improvedSteps, concept } = comparison
  const last = `지난번(${reviewLabel(previous.date)})`
  const fewerSureWrong =
    previous.sureWrong !== null &&
    current.sureWrong !== null &&
    current.sureWrong < previous.sureWrong
  // 정답·시간이 먼저, 그다음이 개념 퀴즈 수, 그다음이 확신 (계획 2-6 의 판단 순서).
  // 몇 단계인지는 아래 숫자 칸이 말한다 (개념 퀴즈 줄까지 센 수라서 문장에는 숫자를 넣지 않는다)
  const headline =
    improvedSteps > 0
      ? `${last}보다 좋아졌어요`
      : concept?.improved
        ? `${last}보다 개념 퀴즈를 적게 풀고 넘어갔어요`
        : fewerSureWrong
          ? `${last}보다 확실하다고 하고 틀린 답이 줄었어요`
          : `${last} 기록과 나란히 봤어요`
  const labels = stepLabels(card)

  // 개념 퀴즈 줄 + 답 단계 줄을 같은 모양으로 만든다
  const lines: Line[] = [
    ...(concept
      ? [
          {
            key: 'concept',
            label: '개념 퀴즈',
            previous: conceptText(concept.previous),
            current: conceptText(concept.current),
            improved: concept.improved,
            best: false,
          },
        ]
      : []),
    ...rows.map((row) => ({
      key: row.stepId,
      label: labels[row.stepId] ?? KIND_LABEL[row.kind],
      previous: cellText(row, row.previous),
      current: cellText(row, row.current),
      improved: row.improved,
      best: row.best,
    })),
  ]
  const wins = lines.filter((l) => l.improved)
  // 판단해보기 점수는 위 숫자 칸에 있어서, 좋아진 게 아니면 아래 목록에서는 뺀다
  const judgement = rows.find((r) => r.kind === 'judgement')
  const rest = lines.filter((l) => !l.improved && l.key !== judgement?.stepId)
  const hasSure = previous.sureWrong !== null && current.sureWrong !== null

  return (
    <section>
      <div className="mm-h-sec">
        <h3>지난번의 나와 비교</h3>
      </div>
      <p className="-mt-1 mb-2.5 text-[15px] font-extrabold break-keep">{headline}</p>

      <dl className="mm-scores mt-0 auto-cols-fr grid-flow-col grid-cols-none">
        <div className="mm-score main">
          <dt>좋아진 단계</dt>
          <dd>
            {wins.length}
            <small>단계</small>
          </dd>
        </div>
        {hasSure && (
          <div className="mm-score">
            <dt>확실한데 틀림</dt>
            <dd>
              {previous.sureWrong}
              <small> → </small>
              {current.sureWrong}
            </dd>
          </div>
        )}
        {judgement && (
          <div className="mm-score">
            <dt>판단 점수</dt>
            <dd>
              {judgement.previous?.score ?? '-'}
              <small> → </small>
              {judgement.current?.score ?? '-'}
            </dd>
          </div>
        )}
      </dl>

      {wins.length > 0 && (
        <>
          <p className="text-blue-ink mt-3.5 mb-1.5 text-[13px] font-extrabold">좋아졌어요</p>
          <ul className="grid gap-1.5">
            {wins.map((l) => (
              <li
                key={l.key}
                className="border-blue grid grid-cols-[1fr_auto] items-center gap-x-2 gap-y-0.5 rounded-2xl border-2 border-b-4 bg-white px-3 py-2.5"
              >
                <strong className="text-[15px] font-extrabold">{l.label}</strong>
                <span className="mm-chip">{l.best ? '최고 기록' : '좋아짐'}</span>
                <span className="col-span-2 flex flex-wrap items-center gap-x-2 text-sm font-extrabold tabular-nums">
                  <span className="text-faint font-bold line-through decoration-[1.5px]">
                    {l.previous}
                  </span>
                  <span aria-hidden>→</span>
                  <span className="text-blue-ink">{l.current}</span>
                </span>
              </li>
            ))}
          </ul>
        </>
      )}

      {rest.length > 0 && (
        <>
          <p className="text-sub mt-3.5 mb-0.5 text-[13px] font-extrabold">
            {wins.length > 0 ? '나머지 단계' : '단계별 기록'}
          </p>
          <ul>
            {rest.map((l) => (
              <li
                key={l.key}
                className="border-line grid grid-cols-[auto_1fr] items-center gap-2 border-t-2 px-0.5 py-2 text-[13.5px] font-bold first:border-t-0"
              >
                <span>
                  {l.label}
                  {l.best && <span className="mm-chip ml-1.5 h-5 px-2 text-[11px]">최고 기록</span>}
                </span>
                <span className="text-sub text-right text-[12.5px] tabular-nums">
                  {l.previous} → {l.current}
                </span>
              </li>
            ))}
          </ul>
        </>
      )}

      <p className="text-faint mt-2.5 text-xs font-semibold break-keep">
        같은 문제를 다시 푼 기록이에요. 문제를 기억해서 빨라졌을 수도 있어요.
        {concept && ' 개념 퀴즈는 풀 때마다 새 문제가 나와요.'}
      </p>
    </section>
  )
}

const KIND_LABEL: Record<GhostRow['kind'], string> = {
  quiz: '퀴즈',
  chart: '차트 읽기',
  causal_order: '인과 순서',
  judgement: '판단해보기',
}

/** 단계 id → 줄 이름. 퀴즈가 여러 개면 "퀴즈 1", "퀴즈 2" */
const stepLabels = (card: CardDetail): Record<string, string> => {
  const quizzes = card.steps.filter((s) => s.kind === 'quiz')
  const labels: Record<string, string> = {}
  for (const s of card.steps) {
    if (s.kind === 'concept') continue
    labels[s.id] =
      s.kind === 'quiz' && quizzes.length > 1
        ? `퀴즈 ${quizzes.indexOf(s) + 1}`
        : KIND_LABEL[s.kind]
  }
  return labels
}

/** "10문제 중 6개". 그 시도에 튜터 기록이 없으면 "-" */
const conceptText = (cell: GhostConceptCell | null): string =>
  cell ? `${cell.quizzes}문제 중 ${cell.correct}개` : '-'

/** "✓ 맞힘 · 12초", "✕ 틀림", "71점". 기록이 없으면 "-" */
const cellText = (row: GhostRow, cell: GhostCell | null): string => {
  if (!cell) return '-'
  if (row.kind === 'judgement') return cell.score === null ? '-' : `${cell.score}점`
  if (cell.isCorrect === null) return '-'
  const mark = cell.isCorrect ? '✓ 맞힘' : '✕ 틀림'
  return cell.seconds === null ? mark : `${mark} · ${cell.seconds}초`
}
