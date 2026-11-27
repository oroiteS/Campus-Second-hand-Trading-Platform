import type { ThemeConfig } from 'antd'

/**
 * 颜色令牌 TS 侧完整镜像（唯一色值来源）：
 * antd 与图表库需具体色值计算衍生变量，无法直接消费 CSS 自定义属性。
 * 本对象 56 个键与 src/styles/tokens.css 的全部 56 个 `--color-*` 令牌按 camelCase ↔ kebab-case
 * 保持严格 1:1 双向同名同值（零单侧孤立键）。
 * 同步义务：tokens.css 与本文件任一处色值增删改时必须同步另一处。
 */
export const COLOR_TOKENS = {
  /* 中性品牌与交互强调（同步 --color-primary*） */
  primary: '#3f3f46',
  primaryHover: '#27272a',
  primaryActive: '#18181b',
  primaryBg: '#f3f4f6',

  /* 交互控件边界与开关轨道（同步 --color-control-* / --color-switch-*） */
  controlBorder: '#767680',
  controlBorderHover: '#52525b',
  controlOutline: 'rgba(63, 63, 70, 0.14)',
  switchOff: '#71717a',
  switchOffHover: '#52525b',

  /* 全站浅灰按钮体系（同步 --color-btn-*） */
  btnPrimaryBg: '#e5e7eb',
  btnPrimaryHover: '#d8dce2',
  btnPrimaryActive: '#cbd0d8',
  btnPrimaryBorder: '#71717a',
  btnPrimaryHoverBorder: '#52525b',
  btnPrimaryActiveBorder: '#3f3f46',
  btnPrimaryText: '#18181b',

  btnBg: '#f3f4f6',
  btnHover: '#e5e7eb',
  btnActive: '#d8dce2',
  btnBorder: '#767680',
  btnText: '#27272a',

  btnDangerBg: '#f3f4f6',
  btnDangerHover: '#e8e3e4',
  btnDangerActive: '#dfd7d8',
  btnDangerBorder: '#b54545',
  btnDangerHoverBorder: '#991b1b',
  btnDangerText: '#b91c1c',
  btnDangerPrimaryText: '#991b1b',

  btnDisabledBg: '#f7f7f8',
  btnDisabledBorder: '#e5e7eb',
  btnDisabledText: '#9ca3af',

  /* 文本（同步 --color-text*） */
  text: '#18181b',
  textSecondary: '#52525b',
  textDisabled: '#63636c',
  textPlaceholder: '#63636c',

  /* 表面与装饰性分割线（同步 --color-page-bg / --color-surface* / --color-border*） */
  pageBg: '#ffffff',
  surface: '#ffffff',
  surfaceSubtle: '#f7f7f8',
  surfaceVariant: '#f3f4f6',
  border: '#e5e7eb',
  borderStrong: '#d1d5db',

  /* 语义色（同步 --color-success* / warning* / error* / info*） */
  success: '#15803d',
  successBg: '#f0fdf4',
  warning: '#b45309',
  warningBg: '#fffbeb',
  error: '#b91c1c',
  errorBg: '#fef2f2',
  info: '#334155',
  infoBg: '#f1f5f9',
  infoBorder: '#cbd5e1',

  /* 统计图表非语义中性灰阶（同步 --color-chart-1..4） */
  chart1: '#27272a',
  chart2: '#52525b',
  chart3: '#8c8c96',
  chart4: '#767680',

  /* 价格与焦点环（同步 --color-price / --color-focus） */
  price: '#c2410c',
  focus: '#3f3f46',
}

/** 统计图表非语义系列中性灰阶（镜像 tokens.css --color-chart-1..4，避免业务页硬编码） */
export const CHART_NEUTRAL_PALETTE: readonly string[] = [
  COLOR_TOKENS.chart1,
  COLOR_TOKENS.chart2,
  COLOR_TOKENS.chart3,
  COLOR_TOKENS.chart4,
]

/**
 * antd 主题配置：白色打底、浅灰点缀、全站按钮统一浅灰色系。
 * 尺寸与 tokens.css 保持同步：圆角 --radius-md（8）、字号 --text-base（16）、控件高度 --touch-target（44）。
 */
export function createAntdTheme(): ThemeConfig {
  const inputActiveShadow = `0 0 0 2px ${COLOR_TOKENS.controlOutline}`

  return {
    token: {
      colorPrimary: COLOR_TOKENS.primary,
      colorPrimaryHover: COLOR_TOKENS.primaryHover,
      colorPrimaryActive: COLOR_TOKENS.primaryActive,
      colorPrimaryBg: COLOR_TOKENS.primaryBg,
      colorPrimaryBgHover: COLOR_TOKENS.btnPrimaryBg,
      colorPrimaryBorder: COLOR_TOKENS.controlBorder,

      colorLink: COLOR_TOKENS.primary,
      colorLinkHover: COLOR_TOKENS.primaryActive,
      colorLinkActive: COLOR_TOKENS.primaryActive,

      colorText: COLOR_TOKENS.text,
      colorTextSecondary: COLOR_TOKENS.textSecondary,
      colorTextTertiary: COLOR_TOKENS.textDisabled,
      colorTextQuaternary: COLOR_TOKENS.textPlaceholder,
      colorTextPlaceholder: COLOR_TOKENS.textPlaceholder,
      colorTextDisabled: COLOR_TOKENS.btnDisabledText,

      colorBgBase: COLOR_TOKENS.pageBg,
      colorBgContainer: COLOR_TOKENS.surface,
      colorBgLayout: COLOR_TOKENS.pageBg,
      colorBgElevated: COLOR_TOKENS.surface,
      colorBgContainerDisabled: COLOR_TOKENS.btnDisabledBg,
      colorFillAlter: COLOR_TOKENS.surfaceSubtle,
      colorFillTertiary: COLOR_TOKENS.surfaceSubtle,
      colorFillSecondary: COLOR_TOKENS.surfaceVariant,

      colorBorder: COLOR_TOKENS.controlBorder,
      colorBorderSecondary: COLOR_TOKENS.border,

      colorSuccess: COLOR_TOKENS.success,
      colorSuccessBg: COLOR_TOKENS.successBg,
      colorWarning: COLOR_TOKENS.warning,
      colorWarningBg: COLOR_TOKENS.warningBg,
      colorError: COLOR_TOKENS.error,
      colorErrorBg: COLOR_TOKENS.errorBg,
      colorInfo: COLOR_TOKENS.info,
      colorInfoBg: COLOR_TOKENS.infoBg,
      colorInfoBorder: COLOR_TOKENS.infoBorder,

      controlOutline: COLOR_TOKENS.controlOutline,
      controlOutlineWidth: 2,
      borderRadius: 8,
      fontSize: 16,
      controlHeight: 44,
    },
    components: {
      Button: {
        /* 仅作用域于 Button：主按钮（type="primary"）采用浅灰底 + 深炭灰字 */
        colorPrimary: COLOR_TOKENS.btnPrimaryBg,
        colorPrimaryHover: COLOR_TOKENS.btnPrimaryHover,
        colorPrimaryActive: COLOR_TOKENS.btnPrimaryActive,
        primaryColor: COLOR_TOKENS.btnPrimaryText,
        primaryShadow: 'none',

        /* 次按钮（default / dashed）采用更浅灰底 + 深炭灰字 */
        defaultBg: COLOR_TOKENS.btnBg,
        defaultHoverBg: COLOR_TOKENS.btnHover,
        defaultActiveBg: COLOR_TOKENS.btnActive,
        defaultColor: COLOR_TOKENS.btnText,
        defaultHoverColor: COLOR_TOKENS.btnPrimaryText,
        defaultActiveColor: COLOR_TOKENS.btnPrimaryText,
        defaultBorderColor: COLOR_TOKENS.btnBorder,
        defaultHoverBorderColor: COLOR_TOKENS.btnPrimaryHoverBorder,
        defaultActiveBorderColor: COLOR_TOKENS.btnPrimaryActiveBorder,
        defaultShadow: 'none',

        /* 幽灵与文字/链接按钮 */
        ghostBg: COLOR_TOKENS.btnBg,
        defaultGhostColor: COLOR_TOKENS.btnText,
        defaultGhostBorderColor: COLOR_TOKENS.btnBorder,
        linkHoverBg: COLOR_TOKENS.btnHover,
        textTextColor: COLOR_TOKENS.btnText,
        textTextHoverColor: COLOR_TOKENS.btnPrimaryText,
        textTextActiveColor: COLOR_TOKENS.btnPrimaryText,
        textHoverBg: COLOR_TOKENS.btnHover,

        /* 危险与禁用态 */
        dangerColor: COLOR_TOKENS.btnDangerText,
        dangerShadow: 'none',
        defaultBgDisabled: COLOR_TOKENS.btnDisabledBg,
        dashedBgDisabled: COLOR_TOKENS.btnDisabledBg,
        borderColorDisabled: COLOR_TOKENS.btnDisabledBorder,
        fontWeight: 500,
      },
      Card: {
        headerBg: COLOR_TOKENS.surface,
        colorBorderSecondary: COLOR_TOKENS.border,
      },
      Table: {
        headerBg: COLOR_TOKENS.surfaceSubtle,
        headerColor: COLOR_TOKENS.textSecondary,
        rowHoverBg: COLOR_TOKENS.surfaceSubtle,
        borderColor: COLOR_TOKENS.border,
      },
      Segmented: {
        trackBg: COLOR_TOKENS.surfaceVariant,
        itemColor: COLOR_TOKENS.textSecondary,
        itemHoverColor: COLOR_TOKENS.text,
        itemHoverBg: COLOR_TOKENS.btnPrimaryBg,
        itemSelectedBg: COLOR_TOKENS.surface,
        itemSelectedColor: COLOR_TOKENS.text,
      },
      Tabs: {
        inkBarColor: COLOR_TOKENS.primary,
        itemColor: COLOR_TOKENS.textSecondary,
        itemHoverColor: COLOR_TOKENS.text,
        itemSelectedColor: COLOR_TOKENS.text,
      },
      Pagination: {
        itemActiveBg: COLOR_TOKENS.btnPrimaryBg,
      },
      Input: {
        hoverBorderColor: COLOR_TOKENS.controlBorderHover,
        activeBorderColor: COLOR_TOKENS.primary,
        activeShadow: inputActiveShadow,
      },
      InputNumber: {
        hoverBorderColor: COLOR_TOKENS.controlBorderHover,
        activeBorderColor: COLOR_TOKENS.primary,
        activeShadow: inputActiveShadow,
        handleVisible: true,
        handleBg: COLOR_TOKENS.btnBg,
        handleActiveBg: COLOR_TOKENS.btnActive,
        handleBorderColor: COLOR_TOKENS.btnBorder,
        handleHoverColor: COLOR_TOKENS.btnPrimaryText,
      },
      Rate: {
        starColor: COLOR_TOKENS.primaryActive,
        starBg: COLOR_TOKENS.controlBorder,
      },
      Select: {
        hoverBorderColor: COLOR_TOKENS.controlBorderHover,
        activeBorderColor: COLOR_TOKENS.primary,
        activeOutlineColor: COLOR_TOKENS.controlOutline,
        optionSelectedBg: COLOR_TOKENS.surfaceVariant,
        optionActiveBg: COLOR_TOKENS.surfaceSubtle,
      },
      Tag: {
        defaultBg: COLOR_TOKENS.surfaceVariant,
        defaultColor: COLOR_TOKENS.textSecondary,
      },
      Switch: {
        colorPrimary: COLOR_TOKENS.primary,
        colorPrimaryHover: COLOR_TOKENS.primaryHover,
      },
      Modal: {
        contentBg: COLOR_TOKENS.surface,
        headerBg: COLOR_TOKENS.surface,
      },
    },
  }
}
