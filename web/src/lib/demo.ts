const DEMO_KEY = 'moneymate.demo'

/**
 * 시연 모드 (#383). 주소에 ?demo=1 로 한 번 들어오면 이 기기에서 켜지고 ?demo=0 으로 끈다.
 * 시작 화면으로 옮겨 가면 주소의 ?demo=1 이 사라지므로, 앱이 처음 뜰 때(이 파일을 읽을 때) 한 번만 본다.
 */
const readDemo = (): boolean => {
  const param = new URLSearchParams(window.location.search).get('demo')
  try {
    if (param === '1') localStorage.setItem(DEMO_KEY, '1')
    if (param === '0') localStorage.removeItem(DEMO_KEY)
    return localStorage.getItem(DEMO_KEY) === '1'
  } catch {
    // 저장소를 못 쓰면 이번에 연 동안만 켜진다
    return param === '1'
  }
}

export const DEMO = readDemo()
