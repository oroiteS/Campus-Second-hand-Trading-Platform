import { io } from 'socket.io-client'

let chatSocket = null
let notifySocket = null

export function getChatSocket() {
  if (!chatSocket) {
    chatSocket = io('/ws/chat', {
      path: '/socket.io',
      auth: (cb) => cb({ token: localStorage.getItem('access_token') || '' })
    })
  }
  return chatSocket
}

export function getNotifySocket() {
  if (!notifySocket) {
    notifySocket = io('/ws/notify', {
      path: '/socket.io',
      auth: (cb) => cb({ token: localStorage.getItem('access_token') || '' })
    })
  }
  return notifySocket
}

export function resetSockets() {
  if (chatSocket) { chatSocket.disconnect(); chatSocket = null }
  if (notifySocket) { notifySocket.disconnect(); notifySocket = null }
}