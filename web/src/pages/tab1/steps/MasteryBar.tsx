import { useEffect, useState } from 'react'

export interface MasteryChange {
  concept: string
  /** 답을 반영하기 전·후의 알 확률 (BKT, 0~1) */
  before: number
  after: number
}

/** 원래 값을 잠깐 보여 준 뒤 움직인다 (ms) */
const WAIT = 500
const MOVE = 900
/** 떨어질 때 남는 연한 자국은 조금 늦게 따라온다 */
const TRAIL_WAIT = 1000
const TRAIL_MOVE = 800
const END = TRAIL_WAIT + TRAIL_MOVE

const easeOut = (t: number) => 1 - (1 - Math.min(Math.max(t, 0), 1)) ** 3
const percent = (p: number) => Math.round(p * 100)

/**
 * 알 확률의 상한 (worker/learner/bkt.py 의 P_MAX 와 같은 값). 계산은 0.99 에서 멈추지만
 * 화면에서는 상한에 닿은 것을 가득 찬 100% 로 보여 준다. 그 아래 값은 그대로다
 */
const P_MAX = 0.99
const shown = (p: number) => (p >= P_MAX - 1e-6 ? 1 : p)

/**
 * 이해도 막대 (#383, #401 부터 모든 사용자): 채점 칸 해설 아래에서 이 개념의 알 확률이 답 하나로 바뀌는 것을 막대로 보여 준다.
 * "매출액 이해도 25% → 58%". 막대와 숫자가 원래 값에서 새 값으로 움직인다. 색은 채점 칸(ok·no)을 따른다
 */
export const MasteryBar = (props: MasteryChange) => {
  const { concept } = props
  const before = shown(props.before)
  const after = shown(props.after)
  const ms = useElapsed(END)
  const now = before + (after - before) * easeOut((ms - WAIT) / MOVE)
  const trail =
    after < before ? before + (after - before) * easeOut((ms - TRAIL_WAIT) / TRAIL_MOVE) : now

  return (
    <div className="mm-mastery">
      {/* 움직이는 숫자를 읽기 프로그램이 계속 읽지 않게, 읽을 글은 따로 둔다 */}
      <span className="sr-only">
        {concept} 이해도 {percent(before)}%에서 {percent(after)}%
      </span>
      <div className="row" aria-hidden>
        <span>{concept} 이해도</span>
        <span className="shrink-0">
          {percent(before)}% → <strong>{percent(now)}%</strong>
        </span>
      </div>
      <div className="track" aria-hidden>
        <i className="trail" style={{ width: `${trail * 100}%` }} />
        <i style={{ width: `${now * 100}%` }} />
      </div>
    </div>
  )
}

/** 화면에 뜬 뒤 지난 시간(ms). end 에서 멈춘다. "동작 줄이기"를 켠 기기는 처음부터 end */
const useElapsed = (end: number): number => {
  const [ms, setMs] = useState(() =>
    window.matchMedia('(prefers-reduced-motion: reduce)').matches ? end : 0,
  )
  const still = ms >= end
  useEffect(() => {
    if (still) return
    const start = performance.now()
    let frame = requestAnimationFrame(function tick(t) {
      setMs(Math.min(Math.max(t - start, 0), end))
      if (t - start < end) frame = requestAnimationFrame(tick)
    })
    return () => cancelAnimationFrame(frame)
  }, [still, end])
  return ms
}
