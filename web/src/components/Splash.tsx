const INK = '#2B3344'

/** 흩어진 아이콘 한 개의 자리·기울기·늦춤 */
const spot = (x: number, y: number, r: number, d: number, s?: number) =>
  ({
    '--x': `${x}%`,
    '--y': `${y}%`,
    '--r': `${r}deg`,
    '--d': `${d}s`,
    ...(s ? { '--s': `${s}px` } : {}),
  }) as React.CSSProperties

const ICON_PATHS = {
  candle: (
    <>
      <path d="M11 3v5M11 22v7M21 6v6M21 20v6" />
      <rect x="7" y="8" width="8" height="14" rx="2" />
      <rect x="17" y="12" width="8" height="8" rx="2" />
    </>
  ),
  coin: (
    <>
      <circle cx="16" cy="16" r="11" />
      <path d="M10.5 12l2.6 8 2.9-7 2.9 7 2.6-8M10 15.5h12" />
    </>
  ),
  up: <path d="M4 23l8-8 5 5 10-11M20 9h7v7" />,
  card: (
    <>
      <rect x="6" y="4" width="20" height="24" rx="4" />
      <path d="M11 11h10M11 16h10M11 21h6" />
    </>
  ),
}

const SPLASH_ICONS: [keyof typeof ICON_PATHS, React.CSSProperties][] = [
  ['candle', spot(9, 9, -14, 0.05)],
  ['coin', spot(74, 7, 12, 0.22, 34)],
  ['up', spot(84, 26, -10, 0.12)],
  ['card', spot(16, 29, 16, 0.4, 26)],
  ['up', spot(6, 66, 10, 0.28, 32)],
  ['card', spot(82, 68, -18, 0.44, 26)],
  ['coin', spot(26, 77, -8, 0.16, 34)],
  ['candle', spot(62, 80, 14, 0.32)],
  ['up', spot(82, 90, -12, 0.08, 28)],
  ['card', spot(46, 93, 20, 0.38, 26)],
]

/**
 * 앱을 열 때마다 한 번: 아이콘이 튀어나오고 워드마크가 올라온 뒤 흰 띠가 화면을 덮으며 걷힌다.
 * 모양은 landing.css 의 .landing .splash 를 그대로 쓰므로 맨 바깥 칸에 landing 을 붙인다.
 */
export const Splash = ({ onSkip }: { onSkip: () => void }) => (
  <div className="landing absolute inset-0 z-50">
    <div className="splash" onClick={onSkip}>
      <div className="splash-icons" aria-hidden>
        {SPLASH_ICONS.map(([name, style], i) => (
          <svg key={i} viewBox="0 0 32 32" style={style}>
            {ICON_PATHS[name]}
          </svg>
        ))}
      </div>
      <div className="splash-core">
        <svg className="splash-face" viewBox="0 0 200 200" aria-hidden>
          <circle cx="100" cy="100" r="88" fill="#FFC94D" stroke="#fff" strokeWidth="6" />
          <ellipse cx="74" cy="92" rx="19" ry="23" fill="#fff" stroke={INK} strokeWidth="5" />
          <ellipse cx="126" cy="92" rx="19" ry="23" fill="#fff" stroke={INK} strokeWidth="5" />
          <circle cx="79" cy="97" r="9" fill={INK} />
          <circle cx="131" cy="97" r="9" fill={INK} />
          <path
            d="M82 134q18 16 36 0"
            fill="none"
            stroke={INK}
            strokeWidth="6"
            strokeLinecap="round"
          />
        </svg>
        <div className="l-display" aria-label="MONEYMATE">
          {[...'MONEYMATE'].map((ch, i) => (
            <span key={i} aria-hidden style={{ '--i': i } as React.CSSProperties}>
              {ch}
            </span>
          ))}
        </div>
        <p className="splash-tag">하루 5분, 뉴스로 배우는 투자</p>
      </div>
      <svg
        className="ribbons"
        viewBox="0 0 390 844"
        preserveAspectRatio="xMidYMid slice"
        aria-hidden
      >
        <path
          className="rb-lemon"
          pathLength="1"
          d="M-70 760 C 120 700, 300 640, 250 470 S 60 300, 200 190 S 400 80, 470 -40"
        />
        <path
          className="rb-white"
          pathLength="1"
          d="M-90 900 C 160 820, 60 560, 215 430 S 320 150, 480 -70"
        />
      </svg>
      <button type="button" className="skip">
        건너뛰기
      </button>
    </div>
  </div>
)
