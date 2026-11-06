import { readSheet } from 'read-excel-file/browser'
import { USE_MOCK } from '../config'

interface RowRecord { cells: string[]; row: number }

// 仅处理 mock 中明确可信的本地测试样例。Worker 超时不是内存或解压量限制，
// 不构成 ZIP 炸弹/实体攻击防护；真实不可信文件须由后端安全校验。
self.addEventListener('message', async (event: MessageEvent<File>) => {
  if (!USE_MOCK) {
    self.postMessage({ ok: false })
    return
  }
  try {
    const rows = await readSheet(event.data, 1, { trim: false })
    if (!Array.isArray(rows)) throw new Error('invalid sheet')
    const records: RowRecord[] = []
    let cellsSeen = 0
    for (let index = 0; index < rows.length; index += 1) {
      const row = rows[index]
      if (!Array.isArray(row)) throw new Error('invalid row')
      cellsSeen += row.length
      if (cellsSeen > 10000) throw new Error('too many cells')
      const cells = row.map((value) => value == null ? '' : String(value))
      while (cells.length < 3) cells.push('')
      records.push({ cells, row: index + 1 })
    }
    self.postMessage({ ok: true, records })
  } catch {
    // 不回显未经信任的文件内容或解析器异常。
    self.postMessage({ ok: false })
  }
})
