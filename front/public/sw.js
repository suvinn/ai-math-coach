// 숙제 알림을 받아 보여 주고, 누르면 숙제 화면을 연다. 화면이나 기록은 저장해 두지 않는다.
self.addEventListener('install', () => self.skipWaiting())
self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()))

self.addEventListener('push', (event) => {
  let message = {}
  try { message = event.data.json() } catch { /* 내용이 없어도 알림은 보여 줘야 한다 */ }
  event.waitUntil(self.registration.showNotification(message.title || '새 숙제가 나왔어요', {
    body: message.body || '', icon: '/icon-192.png', badge: '/badge-96.png', lang: 'ko',
  }))
})

self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  event.waitUntil((async () => {
    const [open] = await self.clients.matchAll({ type: 'window', includeUncontrolled: true })
    try {
      const page = await open.navigate('/')
      await page.focus()
    } catch {
      await self.clients.openWindow('/')
    }
  })())
})
