import { Button, Input, Segmented, Select } from 'antd'
import { listCategories } from '../api/categories'
import { listSchools } from '../api/schools'
import { useAsyncData } from '../hooks/useAsyncData'
import { useAuthStore } from '../stores/authStore'
import type { ProductCondition, ProductListQuery } from '../types'
import { CONDITION_TEXT } from '../utils/statusText'
import './FilterBar.css'

/** 筛选值（列表/搜索共用；价格以字符串暂存，提交前由 validators 预检；
 * keyword 仅列表页消费（契约 GET /api/products，搜索页走 q）；
 * campusId 为校区筛选（b3 遗留 #1，选项取当前用户学校 campuses） */
export interface FilterValues {
  categoryId: number | null
  condition: ProductCondition | null
  priceMin: string
  priceMax: string
  keyword?: string
  campusId?: number | null
}

export type SortValue = NonNullable<ProductListQuery['sort']>

const SORT_OPTIONS: Array<{ label: string; value: SortValue }> = [
  { label: '最新', value: 'newest' },
  { label: '价格从低到高', value: 'price_asc' },
  { label: '价格从高到低', value: 'price_desc' },
]

const CONDITION_OPTIONS: Array<{ label: string; value: ProductCondition }> = (
  ['brand_new', 'as_new', 'excellent', 'good', 'fair'] as const
).map((value) => ({ label: CONDITION_TEXT[value], value }))

export interface FilterPriceErrors {
  min?: string
  max?: string
  range?: string
}

interface FilterBarProps {
  values: FilterValues
  /** 受控：变更即回调（含清除） */
  onChange: (patch: Partial<FilterValues>) => void
  /** 排序（列表专用；搜索页按相似度序不传） */
  sort?: SortValue
  onSortChange?: (sort: SortValue) => void
  /** 价格区间预检错误（页面侧 validators 产出，内联展示） */
  priceErrors?: FilterPriceErrors
  /** 关键词预检错误（页面侧 validators 产出，内联展示；随 showKeyword 出现） */
  keywordError?: string
  /** 文本输入「立即提交」回调（失焦 / 回车）；页面侧据此取消防抖、马上写 URL 取数 */
  onCommitText?: () => void
  /** 是否渲染关键词输入（列表页专用：搜索页有自己的 q 输入框，契约无 keyword 参数） */
  showKeyword?: boolean
  /** id 前缀：列表/搜索两页共用组件时保证表单控件 id 唯一 */
  idPrefix: string
}

/**
 * 列表/搜索共用筛选条：分类下拉（listCategories 缓存于组件级 state）、
 * 成色 5 档、价格区间双输入、关键词（列表专用，showKeyword 开启）、
 * 排序（列表专用）。
 * 受控组件，变更即回调；预检错误由页面传入内联展示（role="alert"）。
 */
export function FilterBar({
  values,
  onChange,
  sort,
  onSortChange,
  priceErrors = {},
  keywordError,
  onCommitText,
  showKeyword = false,
  idPrefix,
}: FilterBarProps) {
  const categories = useAsyncData(listCategories)
  const categoryOptions = (categories.data ?? []).map((category) => ({
    label: category.name,
    value: category.id,
  }))

  // 校区筛选数据源（遗留 #1）：选项仅当前用户学校的 campuses（GET /api/schools 既有客户端）；
  // 单校区学校不渲染筛选器（避免死选项）；管理员无归属学校，不渲染（无交易/发布语义）。
  const currentUser = useAuthStore((s) => s.user)
  const schools = useAsyncData(listSchools)
  const mySchool =
    currentUser?.school != null
      ? (schools.data ?? []).find((school) => school.id === currentUser.school?.id)
      : undefined
  const campusOptions = (mySchool?.campuses ?? []).map((campus) => ({
    label: campus.name,
    value: campus.id,
  }))
  const showCampusFilter = campusOptions.length > 1
  const campusMissing = mySchool == null && currentUser?.school != null && schools.error != null

  return (
    <div className="filter-bar">
      {showKeyword && (
        <div className="filter-bar__field">
          <label htmlFor={`${idPrefix}-keyword`} className="filter-bar__label">
            关键词
          </label>
          <Input
            id={`${idPrefix}-keyword`}
            allowClear
            placeholder="标题关键词，如：键盘"
            value={values.keyword ?? ''}
            onChange={(e) => onChange({ keyword: e.target.value })}
            onBlur={onCommitText}
            onPressEnter={onCommitText}
            aria-invalid={keywordError ? true : undefined}
            aria-describedby={keywordError ? `${idPrefix}-keyword-error` : undefined}
            status={keywordError ? 'error' : undefined}
          />
          {keywordError && (
            <p id={`${idPrefix}-keyword-error`} className="form-field__error" role="alert">
              {keywordError}
            </p>
          )}
        </div>
      )}

      <div className="filter-bar__field">
        <label htmlFor={`${idPrefix}-category`} className="filter-bar__label">
          分类
        </label>
        <Select
          id={`${idPrefix}-category`}
          placeholder={categories.error ? '分类加载失败' : '全部分类'}
          allowClear
          options={categoryOptions}
          value={values.categoryId}
          onChange={(value) => onChange({ categoryId: value ?? null })}
          disabled={categories.loading || categories.error != null}
          status={categories.error ? 'error' : undefined}
        />
        {categories.error && (
          <p className="form-field__error filter-bar__load-error" role="alert">
            {categories.error}
            <Button
              type="link"
              size="small"
              className="filter-bar__retry"
              onClick={categories.reload}
            >
              重试
            </Button>
          </p>
        )}
      </div>

      {showCampusFilter && (
        <div className="filter-bar__field">
          <label htmlFor={`${idPrefix}-campus`} className="filter-bar__label">
            校区
          </label>
          <Select
            id={`${idPrefix}-campus`}
            placeholder={schools.error ? '校区加载失败' : '全部校区'}
            allowClear
            options={campusOptions}
            value={values.campusId ?? null}
            onChange={(value) => onChange({ campusId: value ?? null })}
            disabled={schools.loading || (schools.error != null && mySchool == null)}
            status={campusMissing ? 'error' : undefined}
          />
          {schools.error && mySchool == null && (
            <p className="form-field__error filter-bar__load-error" role="alert">
              {schools.error}
              <Button
                type="link"
                size="small"
                className="filter-bar__retry"
                onClick={schools.reload}
              >
                重试
              </Button>
            </p>
          )}
        </div>
      )}

      <div className="filter-bar__field">
        <label htmlFor={`${idPrefix}-condition`} className="filter-bar__label">
          成色
        </label>
        <Select
          id={`${idPrefix}-condition`}
          placeholder="全部成色"
          allowClear
          options={CONDITION_OPTIONS}
          value={values.condition}
          onChange={(value) => onChange({ condition: value ?? null })}
        />
      </div>

      <div className="filter-bar__field filter-bar__field--price">
        <span className="filter-bar__label" id={`${idPrefix}-price-label`}>
          价格区间（元）
        </span>
        {/* 可见分组名由 role="group" 引用；两个输入各自保留独立可访问名（价格下界/上界），
            不出现「两个输入共用一个名称」 */}
        <div
          className="filter-bar__price-inputs"
          role="group"
          aria-labelledby={`${idPrefix}-price-label`}
        >
          <Input
            id={`${idPrefix}-price-min`}
            inputMode="decimal"
            placeholder="最低"
            value={values.priceMin}
            onChange={(e) => onChange({ priceMin: e.target.value })}
            onBlur={onCommitText}
            onPressEnter={onCommitText}
            aria-label="价格下界"
            aria-invalid={priceErrors.min || priceErrors.range ? true : undefined}
            aria-describedby={
              priceErrors.min || priceErrors.range ? `${idPrefix}-price-error` : undefined
            }
            status={priceErrors.min || priceErrors.range ? 'error' : undefined}
          />
          <span aria-hidden="true">–</span>
          <Input
            id={`${idPrefix}-price-max`}
            inputMode="decimal"
            placeholder="最高"
            value={values.priceMax}
            onChange={(e) => onChange({ priceMax: e.target.value })}
            onBlur={onCommitText}
            onPressEnter={onCommitText}
            aria-label="价格上界"
            aria-invalid={priceErrors.max || priceErrors.range ? true : undefined}
            aria-describedby={
              priceErrors.max || priceErrors.range ? `${idPrefix}-price-error` : undefined
            }
            status={priceErrors.max || priceErrors.range ? 'error' : undefined}
          />
        </div>
        {(priceErrors.min || priceErrors.max || priceErrors.range) && (
          <p id={`${idPrefix}-price-error`} className="form-field__error" role="alert">
            {priceErrors.min ?? priceErrors.max ?? priceErrors.range}
          </p>
        )}
      </div>

      {onSortChange && sort != null && (
        <div className="filter-bar__field filter-bar__field--sort">
          <span className="filter-bar__label" id={`${idPrefix}-sort-label`}>
            排序
          </span>
          <Segmented
            id={`${idPrefix}-sort`}
            className="filter-bar__sort"
            classNames={{ item: 'filter-bar__sort-item', label: 'filter-bar__sort-label' }}
            options={SORT_OPTIONS}
            value={sort}
            onChange={(value) => {
              const next = SORT_OPTIONS.find((option) => option.value === value)
              if (next) {
                onSortChange(next.value)
              }
            }}
            aria-labelledby={`${idPrefix}-sort-label`}
          />
        </div>
      )}
    </div>
  )
}
