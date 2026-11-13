import dayjs from 'dayjs'
import { useState } from 'react'
import type { ChatContentType, ImageRef } from '../types'
import './ChatBubble.css'

/** 消息投递态：乐观占位 pending → ack 落定 confirmed / error 标红 failed */
export type ChatDeliveryStatus = 'pending' | 'confirmed' | 'failed'

interface ChatBubbleProps {
  /** 自己发送靠右、令牌色气泡；对端靠左 */
  mine: boolean
  contentType: ChatContentType
  content: string | null
  image?: ImageRef | null
  createdAt: string
  /** 历史消息恒 confirmed；缺省按 confirmed 渲染 */
  status?: ChatDeliveryStatus
  /** 已读勾选（仅 mine 且 confirmed 时呈现；READ_SYNC 更新） */
  read?: boolean
  /** failed 时的用户可见提示（role="alert" 就地标红） */
  failureText?: string | null
}

/**
 * 聊天气泡（text / image 两态）：
 * - 文本纯文本渲染（React 默认转义，white-space: pre-wrap，长文 anywhere 换行不溢出）；
 * - 图片经 ImageRef.url 渲染（loading lazy + alt + 尺寸上限 + 加载失败占位）；
 * - mine 三态：pending「发送中」/ failed 就地标红（role="alert"）/ confirmed 已读勾选。
 */
export function ChatBubble({
  mine,
  contentType,
  content,
  image,
  createdAt,
  status = 'confirmed',
  read = false,
  failureText,
}: ChatBubbleProps) {
  const [imageBroken, setImageBroken] = useState(false)
  const time = dayjs(createdAt).format('HH:mm')

  return (
    <li
      className={[
        'chat-bubble',
        mine ? 'chat-bubble--mine' : 'chat-bubble--peer',
        status === 'pending' ? 'chat-bubble--pending' : '',
        status === 'failed' ? 'chat-bubble--failed' : '',
      ]
        .filter(Boolean)
        .join(' ')}
    >
      <div className="chat-bubble__body">
        {contentType === 'image' ? (
          imageBroken || !image ? (
            <span className="chat-bubble__image-fallback" role="img" aria-label="图片加载失败">
              图片加载失败
            </span>
          ) : (
            <a
              className="chat-bubble__image-link"
              href={image.url}
              target="_blank"
              rel="noopener noreferrer"
              title="查看原图（在新标签打开）"
              aria-label={mine ? '查看原图：我发送的图片消息' : '查看原图：对方发送的图片消息'}
            >
              <img
                className="chat-bubble__image"
                src={image.url}
                alt={mine ? '我发送的图片消息' : '对方发送的图片消息'}
                loading="lazy"
                decoding="async"
                onError={() => {
                  setImageBroken(true)
                }}
              />
            </a>
          )
        ) : (
          <p className="chat-bubble__text">{content}</p>
        )}
      </div>
      <p className="chat-bubble__meta">
        <time>{time}</time>
        {mine && status === 'pending' && (
          <span className="chat-bubble__state chat-bubble__state--pending">发送中…</span>
        )}
        {mine && status === 'failed' && (
          <span className="chat-bubble__state chat-bubble__state--failed" role="alert">
            {failureText ?? '发送失败'}
          </span>
        )}
        {mine && status === 'confirmed' &&
          (read ? (
            <span className="chat-bubble__state chat-bubble__state--read">✓ 已读</span>
          ) : (
            <span className="chat-bubble__state">已送达</span>
          ))}
      </p>
    </li>
  )
}
