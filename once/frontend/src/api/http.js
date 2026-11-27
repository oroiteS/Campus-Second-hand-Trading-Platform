import axios from 'axios'
import { ElMessage } from 'element-plus'
import router from '../router'

const http = axios.create({
  baseURL: '/api/v1',
  timeout: 15000
})

http.interceptors.request.use(config => {
  const token = localStorage.getItem('access_token')
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

http.interceptors.response.use(
  response => {
    const body = response.data
    if (body && body.status === 'success') {
      return body.data
    }
    if (body && body.status === 'fail') {
      ElMessage.error(body.message || '请求失败')
      return Promise.reject(body)
    }
    return body
  },
  error => {
    const res = error.response
    if (res) {
      const body = res.data
      if (res.status === 401) {
        localStorage.removeItem('access_token')
        localStorage.removeItem('refresh_token')
        router.push({ name: 'login' })
      }
      ElMessage.error(body?.message || '网络错误')
      return Promise.reject(body || error)
    }
    ElMessage.error('网络连接失败')
    return Promise.reject(error)
  }
)

export default http