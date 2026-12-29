// 이 기기의 숙제 알림을 켜고 끈다. 받는 쪽은 public/sw.js, 보내는 쪽은 서버의 quiz/push.py이다.
import { ref } from 'vue'
import api, { unwrap } from '@/api'

const supported = () => 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window
const isApple = () => /iPhone|iPad/.test(navigator.userAgent) || (/Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1)

// 브라우저의 신청 내용을 서버에 적는다. hello면 잘 오는지 볼 수 있게 알림을 하나 보낸다.
async function save(subscription, hello = false) {
  const { endpoint, keys } = subscription.toJSON()
  return unwrap(await api.post('/users/me/push', { endpoint, ...keys, hello }))
}

/** 로그아웃한 기기에는 알림을 보내지 않는다. 실패해도 로그아웃은 한다. */
export async function turnOffPush() {
  try {
    const registration = supported() && await navigator.serviceWorker.getRegistration()
    const subscription = registration && await registration.pushManager.getSubscription()
    if (!subscription) return
    await api.delete('/users/me/push', { data: { endpoint: subscription.endpoint } })
    await subscription.unsubscribe()
  } catch { /* 서버는 다음에 보낼 때 없어진 기기를 지운다 */ }
}

export function usePush() {
  // hidden: 보여 줄 것 없음(켜져 있거나 서버가 알림을 쓰지 않음), off: 켤 수 있음, denied: 휴대폰에서 막음,
  // install: 아이폰이라 홈 화면에 추가해야 함, browser: 이 브라우저로는 받을 수 없음
  const state = ref('hidden')
  let key = ''

  async function load() {
    try {
      key = unwrap(await api.get('/users/me/push')).key
      if (!key) return
      if (!supported()) {
        state.value = isApple() ? 'install' : 'browser'
        return
      }
      const registration = await navigator.serviceWorker.register('/sw.js')
      if (Notification.permission === 'denied') {
        state.value = 'denied'
        return
      }
      const subscription = await registration.pushManager.getSubscription()
      if (subscription && Notification.permission === 'granted') await save(subscription)
      else state.value = 'off'
    } catch { /* 알림을 확인하지 못해도 숙제는 볼 수 있다 */ }
  }

  /** 켰으면 true, 학생이 허용하지 않았으면 false. 허용을 묻는 창은 버튼을 누른 직후에만 뜨므로 가장 먼저 부른다. */
  async function turnOn() {
    const permission = await Notification.requestPermission()
    if (permission !== 'granted') {
      if (permission === 'denied') state.value = 'denied'
      return false
    }
    const registration = await navigator.serviceWorker.ready
    await (await registration.pushManager.getSubscription())?.unsubscribe()   // 서버의 키가 바뀌었을 수 있다
    const bytes = Uint8Array.from(atob(key.replace(/-/g, '+').replace(/_/g, '/')), (c) => c.charCodeAt(0))
    const subscription = await registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: bytes })
    if (!(await save(subscription, true)).sent) {
      await turnOffPush()
      throw new Error('알림을 보내 보지 못함')
    }
    state.value = 'hidden'
    return true
  }

  return { state, load, turnOn }
}
