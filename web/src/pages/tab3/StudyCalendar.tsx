import { useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router'
import { Mate } from '@/components/Mate'
import { withReview } from '@/lib/review'
import type { CalendarCard, CalendarDay } from '@/types/causalMap'

const WEEKDAYS = ['일', '월', '화', '수', '목', '금', '토']

/** 오늘 날짜 (KST, yyyy-MM-dd). 서버가 날짜를 KST 로 자르므로 화면도 KST 로 맞춘다 */
const todayKst = (): string => new Date(Date.now() + 9 * 3600_000).toISOString().slice(0, 10)

const pad = (n: number) => String(n).padStart(2, '0')

/** 'yyyy-MM' 에서 by 달만큼 옮긴 달 */
const shiftMonth = (month: string, by: number): string => {
  const [y, m] = month.split('-').map(Number)
  const total = y * 12 + (m - 1) + by
  return `${Math.floor(total / 12)}-${pad((total % 12) + 1)}`
}

/** 지난 달은 이만큼까지 넘겨 볼 수 있다 */
const MAX_MONTHS_BACK = 12

/** 그 달 칸 목록. 앞쪽 빈칸은 null (일요일 시작) */
const monthCells = (month: string): (string | null)[] => {
  const [y, m] = month.split('-').map(Number)
  const firstDow = new Date(Date.UTC(y, m - 1, 1)).getUTCDay()
  const days = new Date(Date.UTC(y, m, 0)).getUTCDate()
  return [
    ...Array<null>(firstDow).fill(null),
    ...Array.from({ length: days }, (_, i) => `${month}-${pad(i + 1)}`),
  ]
}

const formatDay = (date: string): string => {
  const [y, m, d] = date.split('-').map(Number)
  const dow = WEEKDAYS[new Date(Date.UTC(y, m - 1, d)).getUTCDay()]
  return `${m}월 ${d}일 (${dow})`
}

interface StudyCalendarProps {
  days: CalendarDay[]
  streakDays: number
}

/**
 * 탭3 학습 달력. 문제를 푼 날(KST)에 파란 동그라미, 오늘은 진한 테두리.
 * 한 달을 화면 폭에 꽉 채워 보여 주고 위의 ‹ › 화살표로 달을 넘긴다 (처음엔 이번 달, 기록이 없는 지난 달도 볼 수 있다).
 * 동그라미 날을 누르면 그날 푼 카드뉴스가 아래에 나온다.
 */
export const StudyCalendar = ({ days, streakDays }: StudyCalendarProps) => {
  const today = todayKst()
  const thisMonth = today.slice(0, 7)
  const byDate = useMemo(() => new Map(days.map((d) => [d.date, d.cards])), [days])
  const [month, setMonth] = useState(thisMonth)
  const [selected, setSelected] = useState<string | null>(null)
  // 날짜를 누르면 그날 푼 카드뉴스 목록이 보이게 화면을 내린다 (#330. 목록이 달력 아래라 안 보였다)
  const listRef = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (selected) listRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }, [selected])

  const isThisMonth = month === thisMonth
  const canGoBack = month > shiftMonth(thisMonth, -MAX_MONTHS_BACK)
  const studiedDays = days.filter((d) => d.date.startsWith(month) && d.cards.length > 0).length
  const selectedCards = selected ? (byDate.get(selected) ?? []) : []

  const go = (next: string) => {
    setMonth(next)
    setSelected(null) // 고른 날은 그 달에만 뜻이 있다
  }

  return (
    <section className="px-5">
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-xl font-extrabold tracking-[-0.02em]">학습 달력</h2>
        {isThisMonth ? (
          streakDays > 0 && <span className="mm-chip butter">{streakDays}일째 연속</span>
        ) : (
          <button type="button" className="mm-chip" onClick={() => go(thisMonth)}>
            오늘로
          </button>
        )}
      </div>

      <MonthGrid
        month={month}
        today={today}
        studied={byDate}
        studiedDays={studiedDays}
        selected={selected}
        onSelect={(d) => setSelected((cur) => (cur === d ? null : d))}
        onPrev={canGoBack ? () => go(shiftMonth(month, -1)) : undefined}
        onNext={isThisMonth ? undefined : () => go(shiftMonth(month, 1))}
      />

      <div className="mt-3 scroll-mt-3" ref={listRef}>
        {selected ? (
          <DayCards date={selected} cards={selectedCards} onClose={() => setSelected(null)} />
        ) : studiedDays === 0 && !isThisMonth ? (
          <p className="bg-mist text-sub rounded-[18px] p-3.5 text-center text-[14.5px] font-bold">
            이 달에는 학습한 날이 없어요.
          </p>
        ) : (
          <div className="mm-note">
            <Mate mood={streakDays > 0 ? 'wink' : 'smile'} />
            <p>
              {streakDays > 0
                ? `${streakDays}일째 이어가는 중이에요.`
                : '오늘 첫 카드뉴스를 풀어 볼까요?'}
              <br />
              파란 날짜를 누르면 그날 문제를 다시 볼 수 있어요.
            </p>
          </div>
        )}
      </div>
    </section>
  )
}

interface MonthGridProps {
  month: string
  today: string
  studied: Map<string, CalendarCard[]>
  /** 그 달에 학습한 날 수 */
  studiedDays: number
  selected: string | null
  onSelect: (date: string) => void
  /** 없으면 그 방향 화살표를 끈다 (이번 달의 다음, 가장 오래된 달의 이전) */
  onPrev?: () => void
  onNext?: () => void
}

const MonthGrid = ({
  month,
  today,
  studied,
  studiedDays,
  selected,
  onSelect,
  onPrev,
  onNext,
}: MonthGridProps) => {
  const [y, m] = month.split('-').map(Number)
  return (
    <div className="mm-box mt-2.5 px-3 pt-3.5 pb-4">
      <div className="flex items-center justify-between gap-2">
        <button
          type="button"
          className="mm-cal-arrow"
          onClick={onPrev}
          disabled={!onPrev}
          aria-label="지난 달"
        >
          ‹
        </button>
        <p className="text-[17px] font-extrabold" aria-live="polite">
          {y}년 {m}월
        </p>
        <button
          type="button"
          className="mm-cal-arrow"
          onClick={onNext}
          disabled={!onNext}
          aria-label="다음 달"
        >
          ›
        </button>
      </div>
      <p className="mt-1.5 text-center">
        <span className={`mm-chip ${studiedDays ? '' : 'gray'}`}>
          {studiedDays ? `이 달 ${studiedDays}일 학습` : '학습 기록이 없는 달'}
        </span>
      </p>
      <div className="mm-cal">
        {WEEKDAYS.map((w) => (
          <span key={w}>{w}</span>
        ))}
        {monthCells(month).map((date, i) =>
          date === null ? (
            <i key={`e${i}`} />
          ) : (
            <DayCell
              key={date}
              date={date}
              isToday={date === today}
              isFuture={date > today}
              cards={studied.get(date)}
              isSelected={date === selected}
              onSelect={onSelect}
            />
          ),
        )}
      </div>
    </div>
  )
}

interface DayCellProps {
  date: string
  isToday: boolean
  isFuture: boolean
  cards: CalendarCard[] | undefined
  isSelected: boolean
  onSelect: (date: string) => void
}

const DayCell = ({ date, isToday, isFuture, cards, isSelected, onSelect }: DayCellProps) => {
  const day = Number(date.slice(8))
  const studied = !!cards?.length

  if (!studied) {
    return (
      <span
        className={`d ${isFuture ? 'future' : ''} ${isToday ? 'today' : ''}`}
        aria-label={isToday ? `오늘 ${day}일` : undefined}
      >
        {day}
      </span>
    )
  }

  return (
    <button
      type="button"
      onClick={() => onSelect(date)}
      aria-pressed={isSelected}
      aria-label={`${formatDay(date)} 카드뉴스 ${cards.length}장 다시 보기`}
      className={`d ${isToday ? 'today' : ''}`}
    >
      {day}
    </button>
  )
}

interface DayCardsProps {
  date: string
  cards: CalendarCard[]
  onClose: () => void
}

/** 고른 날에 푼 카드뉴스. 풀었던 내용 보기(그날 답 그대로) / 퀴즈 다시 풀기(처음 상태) */
const DayCards = ({ date, cards, onClose }: DayCardsProps) => {
  return (
    <div aria-live="polite">
      <div className="flex items-baseline justify-between">
        <h3 className="text-[15px] font-extrabold">{formatDay(date)}에 푼 카드뉴스</h3>
        <button type="button" onClick={onClose} className="text-sub text-xs font-bold">
          닫기
        </button>
      </div>
      <ul className="mt-2 space-y-2">
        {cards.map((c) => (
          <li key={c.cardId} className="mm-box p-3.5">
            {c.cardDate !== date && (
              <p className="text-blue-ink text-[11.5px] font-extrabold">
                지난 뉴스 · {formatDay(c.cardDate)}
              </p>
            )}
            <p className="text-[15px] leading-snug font-extrabold">{c.title}</p>
            <p className="text-sub mt-1 text-xs font-semibold">
              {c.stepCount > 0 ? `문제 ${c.stepCount}개 중 ${c.correct}개 맞힘` : '문제 없음'}
              {c.answered < c.stepCount && ` · ${c.stepCount - c.answered}개는 안 풀었어요`}
            </p>
            <div className="mt-3 grid grid-cols-2 gap-2">
              {/* 둘 다 카드뉴스부터 시작해 퀴즈로 이어진다. 보기는 그날 낸 답·채점 결과를 채워서, 다시 풀기는 처음 상태로 */}
              <Link to={withReview(`/news/${c.cardId}`, date)} className="mm-btn sm ghost">
                풀었던 내용 보기
              </Link>
              <Link to={`/news/${c.cardId}`} className="mm-btn sm">
                퀴즈 다시 풀기
              </Link>
            </div>
          </li>
        ))}
      </ul>
    </div>
  )
}
