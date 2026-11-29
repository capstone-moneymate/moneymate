import { useState } from 'react'
import { Link } from 'react-router'
import { Mate } from '@/components/Mate'
import { LAB_GROUPS, LAB_TOPICS } from '@/pages/lab/labData'
import type { LabTopic } from '@/pages/lab/labData'
import { labStatus, loadLab, useLabSync } from '@/pages/lab/labProgress'
import type { LabProgress } from '@/pages/lab/labProgress'

/**
 * 분석 자료 탭 홈. 자료 종류 10가지를 다섯 묶음(기관 · 회사 · 시장 · 전문가 · 나라 경제)으로 보여 준다.
 * 위: 제목 · 검색 · 묶음 칩. 가운데: 이어서 풀 자료 배너(아직 안 푼 첫 자료). 아래: 묶음별 자료 목록.
 * 내용은 화면에 들어 있는 고정 내용이고(labData), 진행 기록은 서버와 이 기기에 남는다(labProgress).
 */
export const LabPage = () => {
  const [local] = useState(loadLab)
  const progress = useLabSync(local) // 서버 기록을 합친다 (다른 기기에서 푼 것도 보인다)
  const [group, setGroup] = useState<string>('전체')
  const [searching, setSearching] = useState(false)
  const [query, setQuery] = useState('')

  const q = query.trim().toLowerCase()
  const shown = LAB_TOPICS.filter(
    (x) =>
      (group === '전체' || x.group === group) &&
      (!q || `${x.name} ${x.badge} ${x.sub}`.toLowerCase().includes(q)),
  )
  const doneCount = LAB_TOPICS.filter((x) => labStatus(progress, x.id) === 'done').length
  const next = LAB_TOPICS.find((x) => labStatus(progress, x.id) !== 'done')

  return (
    <div className="pb-5">
      <header className="px-5 pt-[calc(12px+env(safe-area-inset-top))]">
        <div className="flex items-center gap-2">
          <h1 className="flex-1 text-[22px] font-extrabold tracking-[-0.02em]">분석 자료</h1>
          <button
            type="button"
            onClick={() => {
              setSearching(!searching)
              setQuery('')
            }}
            aria-label="분석 자료 검색"
            aria-expanded={searching}
            className={`mm-round size-[42px] basis-[42px] ${searching ? 'border-blue bg-blue-soft' : ''}`}
          >
            <svg
              width="20"
              height="20"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2.2"
              strokeLinecap="round"
              aria-hidden
            >
              <circle cx="11" cy="11" r="6.5" />
              <path d="M16 16l4.5 4.5" />
            </svg>
          </button>
        </div>
        {searching && (
          <label className="mt-2.5 block">
            <span className="sr-only">분석 자료 검색</span>
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              autoFocus
              autoComplete="off"
              placeholder="자료 이름을 검색하세요"
              className="border-blue h-[46px] w-full rounded-[14px] border-2 px-3.5 text-base font-semibold outline-none"
            />
          </label>
        )}
        <div className="mm-cats" role="tablist" aria-label="자료 묶음">
          {['전체', ...LAB_GROUPS.map((g) => g.id)].map((c) => (
            <button
              key={c}
              type="button"
              role="tab"
              aria-selected={c === group}
              onClick={() => setGroup(c)}
            >
              {c}
            </button>
          ))}
        </div>
      </header>

      <div className="px-5 pt-3.5">
        <section className="mm-banner">
          <Mate mood={next ? 'think' : 'happy'} />
          <div>
            <small>
              {next
                ? `자료 ${LAB_TOPICS.length}개 중 ${doneCount}개 완료`
                : `자료 ${LAB_TOPICS.length}개 완료`}
            </small>
            <strong>{next ? `${next.name}란 무엇일까요?` : '처음부터 다시 풀어볼까요?'}</strong>
            <Link to={`/lab/topic/${(next ?? LAB_TOPICS[0]).id}`} className="mm-btn butter">
              {next ? '바로 풀기' : '다시 풀기'}
            </Link>
          </div>
        </section>

        {shown.length === 0 && <p className="mm-none">맞는 자료가 없어요.</p>}
        {LAB_GROUPS.map((g) => {
          const topics = shown.filter((x) => x.group === g.id)
          if (topics.length === 0) return null
          return (
            <section key={g.id}>
              <div className="mm-h-sec mt-4 mb-2">
                <h2>{g.title}</h2>
                <small>{topics.length}개</small>
              </div>
              <ul className="mm-plist">
                {topics.map((x) => (
                  <li key={x.id}>
                    <TopicRow topic={x} progress={progress} />
                  </li>
                ))}
              </ul>
            </section>
          )
        })}
      </div>
    </div>
  )
}

/**
 * 자료 한 줄: 배지 · 이름과 한 줄 설명 · 상태.
 * 상태는 다 풀었으면 맞힌 수 "2/3"과 막대 세 칸, 푸는 중이면 파란 테두리와 "이어 풀기 ›", 시작 전이면 화살표만.
 */
const TopicRow = ({ topic, progress }: { topic: LabTopic; progress: LabProgress }) => {
  const st = labStatus(progress, topic.id)
  const total = topic.quizzes.length
  const right = progress[topic.id]?.right ?? 0
  return (
    <Link
      to={`/lab/topic/${topic.id}`}
      className={`mm-box ${st === 'started' ? 'border-blue' : ''}`}
    >
      <span className="mm-bdg" style={{ background: topic.color }}>
        {topic.badge}
      </span>
      <span className="min-w-0 flex-1">
        <b className="block text-[15.5px] leading-tight font-extrabold">{topic.name}</b>
        <span className="text-sub block truncate text-[12.5px] font-semibold">{topic.sub}</span>
      </span>
      {st === 'done' ? (
        <span
          className="grid shrink-0 justify-items-end gap-1"
          aria-label={`${total}문제 중 ${right}개 맞힘`}
        >
          <span
            className="font-display text-ok-ink text-[19px] leading-none tabular-nums"
            aria-hidden
          >
            {right}
            <small className="text-faint ml-px font-sans text-xs font-extrabold">/{total}</small>
          </span>
          <span className="flex gap-[3px]" aria-hidden>
            {Array.from({ length: total }, (_, i) => (
              <i
                key={i}
                className={`h-[5px] w-[11px] rounded-full ${i < right ? 'bg-ok' : 'bg-line'}`}
              />
            ))}
          </span>
        </span>
      ) : st === 'started' ? (
        <span className="text-blue-ink shrink-0 text-[13px] font-extrabold">이어 풀기 ›</span>
      ) : (
        <span className="shrink-0 text-xl leading-none font-extrabold text-[#c6ceda]" aria-hidden>
          ›
        </span>
      )}
    </Link>
  )
}
