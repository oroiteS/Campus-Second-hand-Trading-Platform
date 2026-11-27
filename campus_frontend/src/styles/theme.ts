import type { ThemeConfig } from 'antd'

/**
 * antd 主题令牌镜像（TS 侧唯一色值来源）：
 * antd 与图表库需具体色值计算衍生变量，无法直接消费 CSS 自定义属性，
 * 本对象每一项均与 src/styles/tokens.css 中的同名令牌 1:1 严格镜像，无单侧孤立值。
 * 同步义务：tokens.css 与本文件任一处色值改动时必须同步另一处。
 */
const PALETTE = {
  /* 中性强调色（同步 --color-primary*） */
  primary: '#3f3f46',
  primaryHover: '#27272a',
  primaryActive: '#18181b',
  primaryBg: '#f3f4f6',

  /* 文本（同步 --color-text*） */
  text: '#18181b',
  textSecondary: '#52525b',
  textDisabled: '#63636c',
  textPlaceholder: '#63636c',

  /* 表面与边界（同步 --color-page-bg / --color-surface* / --color-border* / --color-control-*） */
  pageBg: '#ffffff',
  surface: '#ffffff',
  surfaceSubtle: '#f7f7f8',
  surfaceVariant: '#f3f4f6',
  border: '#e5e7eb',
  controlBorder: '#767680',
  controlBorderHover: '#52525b',
  controlOutline: 'rgba(63, 63, 70, 0.14)',

  /* 语义色（同步 --color-success / warning / error / info*） */
  success: '#15803d',
  successBg: '#f0fdf4',
  warning: '#b45309',
  warningBg: '#fffbeb',
  error: '#b91c1c',
  errorBg: '#fef2f2',
  info: '#334155',
  infoBg: '#f1f5f9',
  infoBorder: '#cbd5e1',

  /* 浅灰按钮体系（同步 --color-btn-*） */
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

  btnDangerText: '#b91c1c',
  btnDisabledBg: '#f7f7f8',
  btnDisabledBorder: '#e5e7eb',
  btnDisabledText: '#9ca3af',

  /* 统计图表非语义中性灰阶（同步 --color-chart-1..4） */
  chart1: '#27272a',
  chart2: '#52525b',
  chart3: '#8c8c96',
  chart4: '#767680',
}

/** 统计图表非语义系列中性灰阶（镜像 tokens.css --color-chart-1..4，避免业务页硬编码） */
export const CHART_NEUTRAL_PALETTE: readonly string[] = [
  PALETTE.chart1,
  PALETTE.chart2,
  PALETTE.chart3,
  PALETTE.chart4,
]

/**
 * antd 主题配置：白色打底、浅灰点缀、全站按钮统一浅灰色系。
 * 尺寸与 tokens.css 保持同步：圆角 --radius-md（8）、字号 --text-base（16）、控件高度 --touch-target（44）。
 */
export function createAntdTheme(): ThemeConfig {
  const inputActiveShadow = `0 0 0 2px ${PALETTE.controlOutline}`

  return {
    token: {
      colorPrimary: PALETTE.primary,
      colorPrimaryHover: PALETTE.primaryHover,
      colorPrimaryActive: PALETTE.primaryActive,
      colorPrimaryBg: PALETTE.primaryBg,
      colorPrimaryBgHover: PALETTE.btnPrimaryBg,
      colorPrimaryBorder: PALETTE.controlBorder,

      colorLink: PALETTE.primary,
      colorLinkHover: PALETTE.primaryActive,
      colorLinkActive: PALETTE.primaryActive,

      colorText: PALETTE.text,
      colorTextSecondary: PALETTE.textSecondary,
      colorTextTertiary: PALETTE.textDisabled,
      colorTextQuaternary: PALETTE.textPlaceholder,
      colorTextPlaceholder: PALETTE.textPlaceholder,
      colorTextDisabled: PALETTE.btnDisabledText,

      colorBgBase: PALETTE.pageBg,
      colorBgContainer: PALETTE.surface,
      colorBgLayout: PALETTE.pageBg,
      colorBgElevated: PALETTE.surface,
      colorBgContainerDisabled: PALETTE.btnDisabledBg,
      colorFillAlter: PALETTE.surfaceSubtle,
      colorFillTertiary: PALETTE.surfaceSubtle,
      colorFillSecondary: PALETTE.surfaceVariant,

      colorBorder: PALETTE.controlBorder,
      colorBorderSecondary: PALETTE.border,

      colorSuccess: PALETTE.success,
      colorSuccessBg: PALETTE.successBg,
      colorWarning: PALETTE.warning,
      colorWarningBg: PALETTE.warningBg,
      colorError: PALETTE.error,
      colorErrorBg: PALETTE.errorBg,
      colorInfo: PALETTE.info,
      colorInfoBg: PALETTE.infoBg,
      colorInfoBorder: PALETTE.infoBorder,

      controlOutline: PALETTE.controlOutline,
      controlOutlineWidth: 2,
      borderRadius: 8,
      fontSize: 16,
      controlHeight: 44,
    },
    components: {
      Button: {
        /* 仅作用域于 Button：主按钮（type="primary"）采用浅灰底 + 深炭灰字 */
        colorPrimary: PALETTE.btnPrimaryBg,
        colorPrimaryHover: PALETTE.btnPrimaryHover,
        colorPrimaryActive: PALETTE.btnPrimaryActive,
        primaryColor: PALETTE.btnPrimaryText,
        primaryShadow: 'none',

        /* 次按钮（default / dashed）采用更浅灰底 + 深炭灰字 */
        defaultBg: PALETTE.btnBg,
        defaultHoverBg: PALETTE.btnHover,
        defaultActiveBg: PALETTE.btnActive,
        defaultColor: PALETTE.btnText,
        defaultHoverColor: PALETTE.btnPrimaryText,
        defaultActiveColor: PALETTE.btnPrimaryText,
        defaultBorderColor: PALETTE.btnBorder,
        defaultHoverBorderColor: PALETTE.btnPrimaryHoverBorder,
        defaultActiveBorderColor: PALETTE.btnPrimaryActiveBorder,
        defaultShadow: 'none',

        /* 幽灵与文字/链接按钮 */
        ghostBg: PALETTE.btnBg,
        defaultGhostColor: PALETTE.btnText,
        defaultGhostBorderColor: PALETTE.btnBorder,
        linkHoverBg: PALETTE.btnHover,
        textTextColor: PALETTE.btnText,
        textTextHoverColor: PALETTE.btnPrimaryText,
        textTextActiveColor: PALETTE.btnPrimaryText,
        textHoverBg: PALETTE.btnHover,

        /* 危险与禁用态 */
        dangerColor: PALETTE.btnDangerText,
        dangerShadow: 'none',
        defaultBgDisabled: PALETTE.btnDisabledBg,
        dashedBgDisabled: PALETTE.btnDisabledBg,
        borderColorDisabled: PALETTE.btnDisabledBorder,
        fontWeight: 500,
      },
      Card: {
        headerBg: PALETTE.surface,
        colorBorderSecondary: PALETTE.border,
      },
      Table: {
        headerBg: PALETTE.surfaceSubtle,
        headerColor: PALETTE.textSecondary,
        rowHoverBg: PALETTE.surfaceSubtle,
        borderColor: PALETTE.border,
      },
      Segmented: {
        trackBg: PALETTE.surfaceVariant,
        itemColor: PALETTE.textSecondary,
        itemHoverColor: PALETTE.text,
        itemHoverBg: PALETTE.btnPrimaryBg,
        itemSelectedBg: PALETTE.surface,
        itemSelectedColor: PALETTE.text,
      },
      Tabs: {
        inkBarColor: PALETTE.primary,
        itemColor: PALETTE.textSecondary,
        itemHoverColor: PALETTE.text,
        itemSelectedColor: PALETTE.text,
      },
      Pagination: {
        itemActiveBg: PALETTE.btnPrimaryBg,
      },
      Input: {
        hoverBorderColor: PALETTE.controlBorderHover,
        activeBorderColor: PALETTE.primary,
        activeShadow: inputActiveShadow,
      },
      InputNumber: {
        hoverBorderColor: PALETTE.controlBorderHover,
        activeBorderColor: PALETTE.primary,
        activeShadow: inputActiveShadow,
        handleVisible: true,
        handleBg: PALETTE.btnBg,
        handleActiveBg: PALETTE.btnActive,
        handleBorderColor: PALETTE.btnBorder,
        handleHoverColor: PALETTE.btnPrimaryText,
      },
      Rate: {
        starColor: PALETTE.primaryActive,
        starBg: PALETTE.controlBorder,
      },
      Select: {
        hoverBorderColor: PALETTE.controlBorderHover,
        activeBorderColor: PALETTE.primary,
        activeOutlineColor: PALETTE.controlOutline,
        optionSelectedBg: PALETTE.surfaceVariant,
        optionActiveBg: PALETTE.surfaceSubtle,
      },
      Tag: {
        defaultBg: PALETTE.surfaceVariant,
        defaultColor: PALETTE.textSecondary,
      },
      Switch: {
        colorPrimary: PALETTE.primary,
        colorPrimaryHover: PALETTE.primaryHover,
      },
      Modal: {
        contentBg: PALETTE.surface,
        headerBg: PALETTE.surface,
      },
    },
  }
}
