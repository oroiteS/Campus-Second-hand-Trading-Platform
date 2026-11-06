// 本测试覆盖本地文案映射，不替代真实后端锁异常和协议原文验证。
import assert from 'node:assert/strict'
import { errorText } from '../src/utils/errors.ts'

const fixed = '订单当前不可操作，请稍后刷新重试'
const originalWarn = console.warn
const warnings = []
console.warn = (message) => warnings.push(message)
try {
  for (const operation of ['createPayIntent', 'getPayStatus', 'cancelOrder', 'completeOrder', 'reviewOrder']) {
    for (const role of ['admin', 'student']) {
      for (const message of [fixed, '系统繁忙，请稍后重试']) {
        assert.equal(errorText({ operation, status: 409, code: 9003, message, role }), fixed)
      }
      assert.equal(errorText({ operation, status: 500, code: 9003, message: '系统繁忙，请稍后重试', role }), '系统繁忙，请稍后重试')
    }
  }
  assert.equal(warnings.length, 10)
  assert.ok(warnings.every((message) => message === '订单冲突文案与冻结契约不一致'))
  for (const role of ['admin', 'student']) {
    for (const message of ['商品价格已变化，请刷新后重新确认', '不能购买自己发布的商品', '系统繁忙，请稍后重试']) {
      assert.equal(errorText({ operation: 'createOrder', status: 409, code: 9003, message, role }), message)
    }
  }
  const adminDenied = { operation: 'createProduct', status: 409, code: 9003, message: '管理员无交易能力，不能发布商品', role: 'admin' }
  assert.equal(errorText(adminDenied), '管理员账号无该操作权限')
  for (const context of [
    { ...adminDenied, role: 'student' },
    { ...adminDenied, status: 403 },
    { ...adminDenied, code: 1005 },
    { ...adminDenied, message: '系统繁忙，请稍后重试' },
    { ...adminDenied, operation: 'unknownOperation' },
  ]) assert.equal(errorText(context), context.message)
  assert.equal(errorText({ operation: 'listAdminUsers', status: 403, code: 1005, message: '需要管理员权限', role: 'admin' }), '管理员账号无该操作权限')
  assert.equal(errorText({ operation: 'listAdminUsers', status: 403, code: 1005, message: '需要管理员权限', role: 'student' }), '需要管理员权限')
} finally {
  console.warn = originalWarn
}
console.log('五订单入口、角色/状态/文案反例及管理员权限映射测试通过。')
