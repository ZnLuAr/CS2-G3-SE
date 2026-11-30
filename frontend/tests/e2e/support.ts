import type { Page } from '@playwright/test'

/**
 * 把登录态写进 sessionStorage，并拦下身份复核与退出接口：页面据此跳过登录页直接进入外壳。
 * 各用例再按需拦截业务接口（如会员列表）。
 */
export async function signIn(page: Page, actor: object): Promise<void> {
  await page.addInitScript(() => {
    sessionStorage.setItem('gym.session', JSON.stringify({ accessToken: 'mock-token', expiresAt: '2099-01-01T00:00:00Z' }))
  })
  await page.route('**/api/auth/me', route => route.fulfill({ json: actor }))
  await page.route('**/api/auth/logout', route => route.fulfill({ json: { loggedOut: true } }))
}
