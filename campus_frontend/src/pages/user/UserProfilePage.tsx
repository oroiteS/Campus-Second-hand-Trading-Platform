import { Button, Pagination, Rate, Result } from 'antd'
import { useCallback, useState } from 'react'
import { Navigate, useLocation, useNavigate, useParams } from 'react-router-dom'
import { createConversation } from '../../api/conversations'
import { ApiError } from '../../api/http'
import { getPublicProfile, listUserReviews } from '../../api/users'
import { PageHeader } from '../../components/PageHeader'
import { StateView } from '../../components/StateView'
import { useQueryList } from '../../hooks/useQueryList'
import { useAuthPhase, useAuthStore, usePrivacyReadAllowed } from '../../stores/authStore'
import type { Paginated, PublicReviewItem } from '../../types'
import { errorMessage, isTokenInvalidError } from '../../utils/apiError'
import { formatDateTime } from '../../utils/format'
import '../order/order.css'

const PAGE_SIZE = 20

const RATING_KEYS = [5, 4, 3, 2, 1] as const

/**
 * 用户主页（/users/:id，FR-USR-11）：
 * - 展示名 + 头像 + 信誉分（null →「暂无」，Rate 只读展示 average）；
 * - review_stats（count/distribution 摘要）+ on_sale_count + 收到的评价分页列表；
 * - 非本校/不存在 → 404/9002 防探测语义。verified 学生与管理员均可查看。
 */
export function UserProfilePage() {
  const phase = useAuthPhase()
  const privacyAllowed = usePrivacyReadAllowed()
  const identityVersion = useAuthStore((state) => state.identityVersion)
  const location = useLocation()
  const { id } = useParams()

  // 页面入口守卫（与路由层 RequireVerified 双层拦截：游客/未认证不可见）
  if (phase === 'guest') {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />
  }
  if (phase === 'unverified') {
    return <Navigate to="/certification" replace state={{ from: location.pathname }} />
  }

  const userId = Number(id)
  if (!Number.isInteger(userId) || userId <= 0) {
    return (
      <div className="page-container">
        <Result status="404" title="404" subTitle="用户不存在或无权访问" />
      </div>
    )
  }

  if (!privacyAllowed) return <Result status="warning" title="浏览器缓存控制器未验证" subTitle="请停止读取并关闭此页面，在安全环境重开。" />
  return <UserProfile key={`${identityVersion}-${userId}`} userId={userId} />
}

function UserProfile({ userId }: { userId: number }) {
  const navigate = useNavigate()
  const me = useAuthStore((s) => s.user)
  const [page, setPage] = useState(1)
  /** 9002（非本校/不存在，防探测）→ 404 语义，与可重试错误区分 */
  const [notFound, setNotFound] = useState(false)

  /** 发消息（b4 聊天域入口）：与商品详情「联系卖家」同口径；9002 就地提示 */
  const [contactBusy, setContactBusy] = useState(false)
  const [contactNotice, setContactNotice] = useState<string | null>(null)

  function handleSendMessage(): void {
    if (contactBusy) return
    setContactBusy(true)
    setContactNotice(null)
    createConversation(userId)
      .then((conversation) => {
        navigate(`/chat/${conversation.id}`)
      })
      .catch((err: unknown) => {
        if (err instanceof ApiError && err.code === 9002) {
          setContactNotice('无法与该用户发起会话')
        } else if (!isTokenInvalidError(err)) {
          setContactNotice(errorMessage(err, '发起会话失败，请稍后重试'))
        }
      })
      .finally(() => {
        setContactBusy(false)
      })
  }

  const fetchProfile = useCallback(
    () =>
      getPublicProfile(userId).catch((err: unknown) => {
        if (err instanceof ApiError && err.code === 9002) {
          setNotFound(true)
        }
        throw err
      }),
    [userId],
  )
  const {
    data: profile,
    loading,
    error,
    retry,
  } = useQueryList(fetchProfile)

  const fetchReviews = useCallback(
    (): Promise<Paginated<PublicReviewItem>> => listUserReviews(userId, page, PAGE_SIZE),
    [userId, page],
  )
  const {
    data: reviews,
    loading: reviewsLoading,
    fetching: reviewsFetching,
    error: reviewsError,
    retry: retryReviews,
  } = useQueryList(fetchReviews)

  if (notFound) {
    return (
      <div className="page-container">
        <PageHeader title="用户主页" />
        <Result status="404" title="404" subTitle="用户不存在或无权访问" />
      </div>
    )
  }

  return (
    <div className="page-container">
      <PageHeader title="用户主页" />

      <StateView
        loading={loading}
        error={error}
        onRetry={retry}
        empty={!loading && !error && profile == null}
        emptyDescription="用户不存在或无权访问"
      >
        {profile && (
          <div className="user-profile">
            <section className="user-profile__card" aria-label="用户资料">
              <div className="user-profile__head">
                {profile.avatar ? (
                  <img
                    className="user-profile__avatar"
                    src={profile.avatar.url}
                    alt={`${profile.nickname}的头像`}
                    loading="lazy"
                    decoding="async"
                  />
                ) : (
                  <span className="user-profile__avatar-fallback" aria-hidden="true">
                    {profile.nickname.slice(0, 1)}
                  </span>
                )}
                <div className="user-profile__info">
                  <h2 className="user-profile__name">{profile.display_name}</h2>
                  <p className="user-profile__sub">昵称：{profile.nickname}</p>
                  <div className="user-profile__credit">
                    <span className="user-profile__sub">信誉分：</span>
                    {profile.credit_score == null ? (
                      <span className="user-profile__sub">暂无</span>
                    ) : (
                      <>
                        <Rate
                          disabled
                          allowHalf
                          value={profile.credit_score}
                          aria-label={`信誉分 ${profile.credit_score.toFixed(2)} 分（满分 5 分）`}
                        />
                        <span className="user-profile__sub">
                          {profile.credit_score.toFixed(2)} / 5
                        </span>
                      </>
                    )}
                  </div>
                </div>
                {/* 发消息（b4）：认证学生且非本人可见（本人/管理员不渲染；口径同商品详情联系卖家） */}
                {me != null && me.role === 'student' && me.id !== userId && (
                  <div className="user-profile__actions">
                    <Button
                      type="primary"
                      ghost
                      onClick={handleSendMessage}
                      loading={contactBusy}
                      aria-busy={contactBusy}
                    >
                      发消息
                    </Button>
                    {contactNotice && (
                      <p className="form-field__error" role="alert">
                        {contactNotice}
                      </p>
                    )}
                  </div>
                )}
              </div>
            </section>

            <section className="user-profile__card" aria-label="交易与评价统计">
              <h2 className="user-profile__heading">交易与评价</h2>
              <dl className="user-profile__stats">
                <div>
                  <dt>在售商品</dt>
                  <dd>{profile.on_sale_count} 件</dd>
                </div>
                <div>
                  <dt>收到评价</dt>
                  <dd>{profile.review_stats.count} 条</dd>
                </div>
                <div>
                  <dt>平均评分</dt>
                  <dd>
                    {profile.review_stats.average == null
                      ? '暂无'
                      : profile.review_stats.average.toFixed(2)}
                  </dd>
                </div>
              </dl>
              {profile.review_stats.count > 0 && (
                <div className="user-profile__distribution" aria-label="各星级评价分布">
                  {RATING_KEYS.map((star) => (
                    <span className="user-profile__dist-item" key={star}>
                      {star} 星 {profile.review_stats.distribution[star] ?? 0} 条
                    </span>
                  ))}
                </div>
              )}
            </section>

            <section className="user-profile__card" aria-label="收到的评价">
              <h2 className="user-profile__heading">收到的评价</h2>
              <StateView
                loading={reviewsLoading}
                error={reviewsError}
                onRetry={retryReviews}
                empty={(reviews?.items.length ?? 0) === 0 && !reviewsFetching}
                emptyDescription="还没有收到评价"
              >
                {reviews && (
                  <>
                    <p className="product-list__meta" aria-live="polite">
                      共 {reviews.total} 条
                      {reviews.total > 0
                        ? ` · 第 ${reviews.page} / ${Math.max(reviews.pages, 1)} 页`
                        : ''}
                      {reviewsFetching ? ' · 更新中…' : ''}
                    </p>
                    <ul className="user-profile__review-list" aria-busy={reviewsFetching || undefined}>
                      {reviews.items.map((review, index) => (
                        <li className="user-profile__review" key={`${reviews.page}-${index}`}>
                          <div className="user-profile__review-head">
                            <Rate
                              disabled
                              value={review.rating}
                              aria-label={`买家评了 ${review.rating} 星`}
                            />
                            <p className="user-profile__reviewer">{review.reviewer}</p>
                          </div>
                          {review.content && (
                            <p className="user-profile__review-content">{review.content}</p>
                          )}
                          <p className="user-profile__review-time">
                            {formatDateTime(review.created_at)}
                          </p>
                        </li>
                      ))}
                    </ul>
                    <Pagination
                      className="product-list__pagination"
                      current={reviews.page}
                      total={reviews.total}
                      pageSize={reviews.page_size}
                      showSizeChanger={false}
                      hideOnSinglePage
                      onChange={setPage}
                    />
                  </>
                )}
              </StateView>
            </section>
          </div>
        )}
      </StateView>
    </div>
  )
}
