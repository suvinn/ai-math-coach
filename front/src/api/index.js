// 📄 src/api/index.js
import axios from 'axios'

const api = axios.create({
  // 기본값은 같은 주소의 /api — 개발 중에는 vite.config.js의 프록시가 백엔드로 넘긴다
  baseURL: import.meta.env.VITE_API_BASE_URL || '/api/v1',
  withCredentials: true,
})

function getCookie(name) {
  const match = document.cookie.match(new RegExp('(^|;\\s*)' + name + '=([^;]*)'))
  return match ? decodeURIComponent(match[2]) : null
}

api.interceptors.request.use((config) => {
  const method = (config.method || 'get').toLowerCase()
  if (['post', 'put', 'patch', 'delete'].includes(method)) {
    const token = getCookie('csrftoken')
    if (token) config.headers['X-CSRFToken'] = token
  }
  return config
})

export function unwrap(res) {
  return res.data?.data ?? res.data
}

export default api