/** 激活码与会员状态相关接口。 */
import { authRequest } from './http'

export type MemberStatus = {
  id: string
  activated: boolean
  vip_expire_at: string | null
  is_permanent: boolean
  days_left: number
  /** 未激活为 true。前端只用它决定「是否引导输入激活码」，不做任何购买引导 */
  activation_required: boolean
}

export type ActivateResult = {
  ok: boolean
  plan_name: string
  added_days: number
  vip_expire_at: string
  is_permanent: boolean
  days_left: number
  activated: boolean
  message?: string
}

/** 'YYYY-MM-DD HH:MM:SS' → '2027-11-18' */
export function formatExpire(value?: string | null): string {
  if (!value) return '--'
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(value)
  return match ? `${match[1]}-${match[2]}-${match[3]}` : value
}

/** 'YYYY-MM-DD HH:MM:SS' → '2027年11月18日' */
export function formatExpireCn(value?: string | null): string {
  if (!value) return '--'
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(value)
  if (!match) return value
  return `${match[1]}年${Number(match[2])}月${Number(match[3])}日`
}

export const activationApi = {
  /** 当前用户的会员状态。进首页、进「我的」时各调一次即可。 */
  me: () => authRequest<MemberStatus>({ path: '/auth/me', method: 'GET', timeout: 15000 }),
  /** 兑换激活码。失败时后端用 4xx + detail 说明原因，前端直接展示。 */
  activate: (code: string) =>
    authRequest<ActivateResult>({
      path: '/auth/activate',
      method: 'POST',
      data: { code },
      timeout: 30000,
    }),
}
