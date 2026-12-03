import { useState } from 'react'
import { Link } from 'react-router'
import { loadPick, savePick, type UpDownPick } from '@/lib/updownPick'
import type { StockChart } from '@/types/news'

interface UpDownQuizProps {
  /**
   * 퀴즈용으로 맞춘 차트 (StockChartCard 의 quizChart): today 가 퀴즈가 묻는 날, todayClose 가 그날 종가,
   * candles 는 그 전날까지. 묻는 날의 종가를 모르면 todayClose 가 null 이다
   */
  chart: StockChart
  /** 묻는 날이 오늘(홈 카드 날짜)인지. 아니면 가장 최근 거래일을 묻는다 */
  isToday: boolean
  /** 답을 골랐을 때. 차트 카드가 가려 둔 그날 가격을 보여 준다 */
  onPick: () => void
}

/**
 * 차트 아래 O/X 퀴즈: "오늘 NVDA, 어제보다 올랐을까요?"
 * O/X 위에 카드뉴스 링크를 둔다: 읽고 고를지 바로 고를지 사용자가 정한다. 고르기 전 "카드뉴스 먼저 보기",
 * 고른 뒤 같은 자리에서 "왜 그런지 카드뉴스로 확인하기"로 글만 바뀐다.
 * 고르면 바로 정답과 등락률을 O/X 아래에 보여 준다 (기다리지 않는다). 한 번 고르면 바꿀 수 없다.
 * 정답은 코드가 정한다: 묻는 날 종가 > 그 전날 종가 → O, < → X, 같으면 둘 다 아님.
 * 오늘 종가가 아직 없으면(장 마감 전, 휴장일) 가장 최근 거래일을 묻는다. 그날 봉과 가격은 고르기 전까지
 * 차트 카드가 가려 둔다. 묻는 날의 종가를 알 수 없으면 퀴즈는 내지 않고 카드뉴스 버튼만 보여 준다.
 * 고른 답은 서버 API 가 없어서 이 기기에만 저장한다 (lib/updownPick).
 */
export const UpDownQuiz = ({ chart, isToday, onPick }: UpDownQuizProps) => {
  const [pick, setPick] = useState<UpDownPick | null>(() => loadPick(chart.ticker, chart.today))
  const before = chart.candles[chart.candles.length - 1]
  const chg = chart.todayClose !== null && before ? chart.todayClose / before.close - 1 : null

  const cardLink = chart.todayCardId && (
    <Link to={`/news/${chart.todayCardId}`} className="mm-btn sm mt-3">
      {pick ? '왜 그런지 카드뉴스로 확인하기' : '카드뉴스로 확인하기'}
    </Link>
  )
  // 카드뉴스 링크를 O/X 위에 둔다. 아래에 두면 먼저 찍고 나서야 링크를 봐 찍기 문제가 됐다.
  // 읽고 고를지 바로 고를지는 사용자가 정한다. 고른 뒤에도 자리는 그대로 두고 글만 바꾼다 (모양이 갑자기 바뀌지 않게)
  const readFirst = chart.todayCardId && (
    <div className="mb-3">
      <p className="text-sub text-[13px] leading-snug font-semibold break-keep">
        {pick ? '왜 그런지는 카드뉴스에 있어요' : '카드뉴스를 읽고 골라도 되고, 바로 골라도 돼요'}
      </p>
      <Link to={`/news/${chart.todayCardId}`} className="mm-btn sm mt-2">
        {pick ? '왜 그런지 카드뉴스로 확인하기' : '카드뉴스 먼저 보기'}
      </Link>
    </div>
  )

  // 묻는 날의 종가를 모른다: 퀴즈를 내지 않는다
  if (chg === null) {
    return cardLink ? <div className="border-line mt-2.5 border-t-2">{cardLink}</div> : null
  }

  const answer: UpDownPick | 'flat' = chg > 0 ? 'up' : chg < 0 ? 'down' : 'flat'
  const day = isToday ? '오늘' : dayLabel(chart.today)

  const choose = (next: UpDownPick) => {
    if (pick) return // 정답을 본 뒤에는 바꿀 수 없다
    setPick(next)
    savePick(chart.ticker, chart.today, next)
    onPick()
  }

  return (
    <div className="border-line mt-2.5 border-t-2 pt-3">
      {readFirst}
      {/* UI 시안 app.html 의 O/X 줄: 왼쪽 질문, 오른쪽에 빨강 O · 파랑 X 버튼 */}
      <div className="flex items-center gap-2">
        <p className="min-w-0 flex-1 text-[15px] leading-snug font-extrabold">
          {day} {chart.market === 'KR' ? chart.name : chart.ticker},
          <br />
          {isToday ? '어제' : '전날'}보다 올랐을까요?
        </p>
        <div className="flex shrink-0 gap-2" role="group" aria-label={`${day} 올랐을지 고르기`}>
          {(['up', 'down'] as const).map((kind) => (
            <button
              key={kind}
              type="button"
              aria-pressed={pick === kind}
              disabled={pick !== null}
              onClick={() => choose(kind)}
              className={`mm-ox ${kind === 'up' ? 'o' : 'x'} ${pick !== null && pick !== kind ? 'dim' : ''}`}
            >
              {kind === 'up' ? 'O 올랐다' : 'X 내렸다'}
            </button>
          ))}
        </div>
      </div>

      {pick ? (
        <div role="status" className="bg-blue-soft mt-3 rounded-[14px] px-3.5 py-3">
          <p className="text-[14.5px] leading-normal font-bold">
            <b className="text-blue-ink">
              {answer === 'flat' ? '' : pick === answer ? '정답! ' : '아쉬워요. '}
              {isToday ? '오늘은' : `${day}에는`}
            </b>{' '}
            <span
              className={answer === 'up' ? 'text-up' : answer === 'down' ? 'text-down' : 'text-sub'}
            >
              {answer === 'flat'
                ? '전날과 같은 값으로 마감했어요'
                : `${(Math.abs(chg) * 100).toFixed(2)}% ${answer === 'up' ? '올랐어요' : '내렸어요'}`}
            </span>
          </p>
        </div>
      ) : null}
    </div>
  )
}

/** '2026-11-27' → '11/27(금)' */
const dayLabel = (date: string): string => {
  const [y, m, d] = date.split('-').map(Number)
  return `${m}/${d}(${'일월화수목금토'[new Date(Date.UTC(y, m - 1, d)).getUTCDay()]})`
}
