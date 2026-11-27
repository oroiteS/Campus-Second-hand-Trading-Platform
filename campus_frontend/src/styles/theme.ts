import type { ThemeConfig } from 'antd'

/**
 * antd 主题令牌镜像（TS 侧唯一色值来源）：
 * antd 需具体色值计算衍生变量，无法直接消费 CSS 自定义属性，
 * 因此在此严格镜像 src/styles/tokens.css 中的明亮白灰令牌。
 * 同步义务：tokens.css 与本文件任一处色值改动时必须同步另一处。
 */
const PALETTE = {
  /* 中性强调色（同步 --color-primary*） */
  primary: '#3f3f46',
  primaryHover: '#27272a',
  primaryActive: '#18181b',
  primaryBg: '#f3f4f6',
  primaryBorder: '#d1d5db',

  /* 文本（同步 --color-text*） */
  text: '#18181b',
  textSecondary: '#52525b',
  textTertiary: '#71717a',
  textQuaternary: '#a1a1aa',

  /* 表面与边框（同步 --color-surface* / --color-border*） */
  bgBase: '#ffffff',
  bgContainer: '#ffffff',
  bgLayout: '#ffffff',
  bgElevated: '#ffffff',
  surfaceSubtle: '#f7f7f8',
  surfaceVariant: '#f3f4f6',
  border: '#e5e7eb',
  borderStrong: '#d1d5db',

  /* 语义色（同步 --color-success / warning / error / info） */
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
  btnPrimaryBorder: '#cfd4dc',
  btnPrimaryHoverBorder: '#bfc6d0',
  btnPrimaryActiveBorder: '#b0b8c4',
  btnPrimaryText: '#18181b',

  btnBg: '#f3f4f6',
  btnHover: '#e5e7eb',
  btnActive: '#d8dce2',
  btnBorder: '#d8dce2',
  btnText: '#27272a',

  btnDangerText: '#b91c1c',
  btnDisabledBg: '#f7f7f8',
  btnDisabledBorder: '#e5e7eb',
  btnDisabledText: '#9ca3af',

  /* 中性聚焦描边（替代默认蓝光） */
  controlOutline: 'rgba(63, 63, 70, 0.14)',
  inputActiveShadow: '0 0 0 2px rgba(63, 63, 70, 0.12)',
} as const

/**
 * antd 主题配置：白色打底、浅灰点缀、全站按钮统一浅灰色系。
 * 尺寸与 tokens.css 保持同步：圆角 --radius-md（8）、字号 --text-base（16）、控件高度 --touch-target（44）。
 */
export function createAntdTheme(): ThemeConfig {
  return {
    token: {
      colorPrimary: PALETTE.primary,
      colorPrimaryHover: PALETTE.primaryHover,
      colorPrimaryActive: PALETTE.primaryActive,
      colorPrimaryBg: PALETTE.primaryBg,
      colorPrimaryBgHover: PALETTE.btnPrimaryBg,
      colorPrimaryBorder: PALETTE.primaryBorder,

      colorLink: PALETTE.primary,
      colorLinkHover: PALETTE.primaryActive,
      colorLinkActive: PALETTE.primaryActive,

      colorText: PALETTE.text,
      colorTextSecondary: PALETTE.textSecondary,
      colorTextTertiary: PALETTE.textTertiary,
      colorTextQuaternary: PALETTE.textQuaternary,
      colorTextDisabled: PALETTE.btnDisabledText,

      colorBgBase: PALETTE.bgBase,
      colorBgContainer: PALETTE.bgContainer,
      colorBgLayout: PALETTE.bgLayout,
      colorBgElevated: PALETTE.bgElevated,
      colorBgContainerDisabled: PALETTE.btnDisabledBg,
      colorFillAlter: PALETTE.surfaceSubtle,
      colorFillTertiary: PALETTE.surfaceSubtle,
      colorFillSecondary: PALETTE.surfaceVariant,

      colorBorder: PALETTE.borderStrong,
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
        linkHoverBg: PALETTE.btnBg,
        textHoverBg: PALETTE.btnBg,

        /* 危险与禁用态 */
        dangerColor: PALETTE.btnDangerText,
        dangerShadow: 'none',
        defaultBgDisabled: PALETTE.btnDisabledBg,
        dashedBgDisabled: PALETTE.btnDisabledBg,
        borderColorDisabled: PALETTE.btnDisabledBorder,
        fontWeight: 500,
      },
      Card: {
        headerBg: PALETTE.bgContainer,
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
        itemSelectedBg: PALETTE.bgContainer,
        itemSelectedColor: PALETTE.text,
      },
      Tabs: {
        inkBarColor: PALETTE.primary,
        itemColor: PALETTE.textSecondary,
        itemHoverColor: PALETTE.text,
        itemSelectedColor: PALETTE.text,
      },
      Pagination: {
        itemActiveBg: PALETTE.surfaceVariant,
      },
      Input: {
        hoverBorderColor: PALETTE.primary,
        activeBorderColor: PALETTE.primary,
        activeShadow: PALETTE.inputActiveShadow,
      },
      InputNumber: {
        hoverBorderColor: PALETTE.primary,
        activeBorderColor: PALETTE.primary,
        activeShadow: PALETTE.inputActiveShadow,
      },
      Select: {
        hoverBorderColor: PALETTE.primary,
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
        contentBg: PALETTE.bgContainer,
        headerBg: PALETTE.bgContainer,
      },
    },
  }
}
