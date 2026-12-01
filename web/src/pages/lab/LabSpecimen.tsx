import type { ReactNode } from 'react'
import { USE_MOCK } from '@/api/client'
import { useFiling13f } from '@/api/lab'
import { useEtfDaily } from '@/api/overlap'
import { Mate } from '@/components/Mate'
import { MACRO_EVENTS, MACRO_SOURCE } from '@/pages/lab/labCalendar'
import type { LabDoc } from '@/pages/lab/labData'

/**
 * 분석 자료 개념 화면의 2장: "실제로는 이렇게 생겼어요".
 * 실제 자료 한 장을 문서 모양으로 보여 주고, 번호(1·2·3)를 붙여 어디를 봐야 하는지 짚는다.
 * 값은 서버·수집 자료에서 받은 그대로 보여 준다 (화면은 날짜·숫자 표기만 바꾼다).
 * - 13f: GET /api/lab/13f (큰손 한 곳의 가장 최근 분기, 보유 주식 수가 많은 종목)
 * - etf: GET /api/etf/daily (액티브 ETF 가 전 거래일보다 늘린·줄인 종목)
 * - calendar: 수집해 둔 발표 일정표 (labCalendar.ts)
 * 못 불러오거나 자료가 비어 있으면 안내 한 줄만 보여 준다 (다음 버튼은 그대로 눌러 퀴즈로 간다).
 */
export const LabSpecimen = ({ doc, name }: { doc: LabDoc; name: string }) => (
  <>
    <div className="mm-say">
      <Mate mood="hi" />
      <div className="mm-bub">
        <small>분석 자료 · {name}</small>
        <p>실제로는 이렇게 생겼어요</p>
      </div>
    </div>
    {doc === '13f' ? <Doc13f /> : doc === 'etf' ? <DocEtf /> : <DocCalendar />}
  </>
)

/** '2026-09-30' → '2026년 9월 30일' */
const dateLabel = (date: string): string => {
  const [y, m, d] = date.split('-').map(Number)
  return `${y}년 ${m}월 ${d}일`
}

const Dot = ({ n }: { n: number }) => <span className="dot">{n}</span>

interface SheetProps {
  title: string
  /** 오른쪽 위 작은 글자 (누가 낸 자료인지) */
  by: string
  children: ReactNode
  source: string
  /** 번호 설명 세 줄: [굵은 이름, 설명] */
  pins: [string, string][]
  /** 목 데이터로 그린 화면이면 true. 딱지를 "실제 자료" 대신 "목 데이터"로 바꾼다 */
  mock?: boolean
}

/** 문서 한 장 + 아래 번호 설명 */
const Sheet = ({ title, by, children, source, pins, mock = false }: SheetProps) => (
  <>
    <div className="mm-doc">
      <span className="stamp">{mock ? '화면 확인용 목 데이터' : '실제 자료'}</span>
      <div className="dh">
        <b>{title}</b>
        <span>{by}</span>
      </div>
      {children}
      <p className="src">{source}</p>
    </div>
    <ol className="mm-pins">
      {pins.map(([name, text], i) => (
        <li key={name}>
          <i aria-hidden>{i + 1}</i>
          <span>
            <b>{name}</b>
            {text}
          </span>
        </li>
      ))}
    </ol>
  </>
)

const Message = ({ text }: { text: string }) => <p className="mm-ctx text-sub text-sm">{text}</p>

const Doc13f = () => {
  const { data, isPending, isError } = useFiling13f()
  if (isPending) return <Message text="실제 공시를 불러오는 중이에요…" />
  if (isError || !data.periodEnd || !data.filedAt || data.holdings.length === 0)
    return <Message text="지금은 실제 공시를 불러오지 못했어요. 문제로 넘어가도 괜찮아요." />

  return (
    <Sheet
      title="FORM 13F"
      mock={USE_MOCK}
      by={data.filerName ?? ''}
      source="출처 SEC EDGAR · 보유 주식 수가 많은 순서로 3개"
      pins={[
        ['기준일', '은 분기 말이에요. 이날 들고 있던 종목이에요.'],
        ['제출일', '은 최대 45일 뒤예요. 그사이 팔았을 수도 있어요.'],
        ['보유 주식 수', '를 지난 분기와 비교해 늘었는지 줄었는지 봐요.'],
      ]}
    >
      <div className="meta">
        <span className="hl">
          <Dot n={1} />
          기준일 {dateLabel(data.periodEnd)}
        </span>
        <span>
          <Dot n={2} />
          제출일 {dateLabel(data.filedAt)}
        </span>
      </div>
      <table>
        <thead>
          <tr>
            <th scope="col">종목</th>
            <th scope="col">보유 주식 수</th>
          </tr>
        </thead>
        <tbody>
          {data.holdings.map((h, i) => (
            <tr key={`${h.ticker}:${h.issuerName}`} className={i === 0 ? 'hl' : ''}>
              <td>
                {i === 0 && <Dot n={3} />}
                {h.ticker ?? h.issuerName ?? '-'}
                {h.ticker && h.issuerName && <small> {h.issuerName}</small>}
              </td>
              <td>{h.shares.toLocaleString('ko-KR')}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Sheet>
  )
}

/** 0.0512 → '+5.12%' */
const pct = (v: number) => `${v > 0 ? '+' : ''}${(v * 100).toFixed(2)}%`

const DocEtf = () => {
  const { data, isPending, isError } = useEtfDaily()
  if (isPending) return <Message text="실제 자료를 불러오는 중이에요…" />
  const up = data?.topIncrease.slice(0, 2) ?? []
  const down = data?.topDecrease.slice(0, 1) ?? []
  const snapshot = data?.etfs[0]?.snapshotDate
  if (isError || !snapshot || (up.length === 0 && down.length === 0))
    return <Message text="지금은 실제 자료를 불러오지 못했어요. 문제로 넘어가도 괜찮아요." />

  return (
    <Sheet
      title="ETF 구성 종목"
      mock={USE_MOCK}
      by="액티브 ETF"
      source="출처 운용사가 매일 공개하는 구성 종목 · 전 거래일과 비교"
      pins={[
        ['기준일', '을 봐요. 13F와 달리 매일 새로 나와요.'],
        ['늘린 종목', '은 매니저가 전날보다 더 담은 종목이에요.'],
        ['줄인 종목', '이 나쁜 신호라고 단정할 수는 없어요. 비중 조절일 수 있어요.'],
      ]}
    >
      <div className="meta">
        <span className="hl">
          <Dot n={1} />
          기준일 {dateLabel(snapshot)}
        </span>
      </div>
      <table>
        <thead>
          <tr>
            <th scope="col">종목</th>
            <th scope="col">전 거래일 대비</th>
          </tr>
        </thead>
        <tbody>
          {[...up, ...down].map((m, i) => (
            <tr
              key={`${m.etfCode}:${m.rawCode}`}
              className={i === 0 || i === up.length ? 'hl' : ''}
            >
              <td>
                {i === 0 && up.length > 0 && <Dot n={2} />}
                {i === up.length && <Dot n={3} />}
                {m.ticker ?? m.stockName ?? m.rawCode}
                <small> {m.etfCode}</small>
              </td>
              <td className={m.dayChgPct > 0 ? 'text-up' : 'text-down'}>{pct(m.dayChgPct)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Sheet>
  )
}

/** 오늘 날짜 (KST, yyyy-MM-dd) */
const todayKst = (): string => new Date(Date.now() + 9 * 3600_000).toISOString().slice(0, 10)

const DocCalendar = () => {
  const today = todayKst()
  // 다가오는 일정부터 3개. 모자라면 가장 최근에 지난 일정으로 채운다
  const coming = MACRO_EVENTS.filter((e) => e.date >= today).slice(0, 3)
  const past = MACRO_EVENTS.filter((e) => e.date < today).slice(coming.length - 3 || undefined)
  const shown = coming.length >= 3 ? coming : [...past.slice(-(3 - coming.length)), ...coming]
  if (shown.length === 0) return <Message text="보여 줄 일정이 없어요. 문제로 넘어가도 괜찮아요." />

  return (
    <Sheet
      title="경제 지표 일정"
      by="금리 결정 회의"
      source={MACRO_SOURCE}
      pins={[
        ['날짜', '가 미리 정해져 있어요. 이날 시장이 크게 움직일 수 있어요.'],
        ['어느 나라', ' 발표인지 봐요. 미국 일정은 한국 시각으로 다음 날 새벽이에요.'],
        ['무엇을', ' 정하는지 봐요. 결과보다 시장 예상과의 차이가 중요해요.'],
      ]}
    >
      <table>
        <thead>
          <tr>
            <th scope="col">
              <Dot n={1} />
              날짜
            </th>
            <th scope="col" className="text-left!">
              <Dot n={2} />
              나라 · <Dot n={3} />
              발표
            </th>
          </tr>
        </thead>
        <tbody>
          {shown.map((e) => (
            <tr key={e.id} className={e.date >= today ? 'hl' : ''}>
              <td>
                {dateLabel(e.date).replace(/^\d+년 /, '')}
                {e.date < today && <small> 지남</small>}
              </td>
              <td className="text-left!">
                {e.market === 'US' ? '미국' : '한국'} · {e.title}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </Sheet>
  )
}
