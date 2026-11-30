import { readdirSync, readFileSync } from 'node:fs'
import { join, relative } from 'node:path'
import { describe, expect, it } from 'vitest'

// 设计系统的两条规则（frontend/README.md「设计系统」）在这里变成检查，避免只靠提醒维持：
// 1. 页面组件只用 styles.css 里的变量与全局类，不写颜色、主题选择器或外链字体；
// 2. 字体包只在 main.ts 导入一次，删掉那两行就整体回退到系统字体。
// 用 cwd 定位 src：Vitest 在 frontend/ 启动；jsdom 环境下 import.meta.url 不是 file 协议。
const SRC = join(process.cwd(), 'src')

/** src 下指定扩展名的全部源码文件，返回相对 src 的路径（正斜杠，断言信息在 Windows 上也稳定）。 */
function sourceFiles(extension: string): string[] {
  return readdirSync(SRC, { withFileTypes: true, recursive: true })
    .filter(entry => entry.isFile() && entry.name.endsWith(extension))
    .map(entry => relative(SRC, join(entry.parentPath, entry.name)).replaceAll('\\', '/'))
}

function read(path: string): string {
  return readFileSync(join(SRC, path), 'utf8')
}

describe('设计令牌', () => {
  it('组件源码里没有 hex / rgb() 颜色、data-theme 选择器或外链字体', () => {
    const forbidden = /(^|[^\w&])#[0-9a-f]{3,8}\b|rgba?\(|https:\/\/fonts|data-theme/i
    const offenders = sourceFiles('.vue').filter(path => forbidden.test(read(path)))
    expect(offenders).toEqual([])
  })

  it('字体包只在 main.ts 导入一处', () => {
    const importers = [...sourceFiles('.ts'), ...sourceFiles('.vue')]
      .filter(path => /@fontsource/.test(read(path)))
    expect(importers).toEqual(['main.ts'])
  })

  it('窄屏卡片式表格的表头只是视觉隐藏：不用 display: none，表头留在无障碍树里', () => {
    const narrow = read('app/styles.css').split('@media (max-width: 719px)')[1]!
    expect(narrow).not.toMatch(/\.data thead\s*\{[^}]*display:\s*none/)
    expect(narrow).toMatch(/\.data thead th\s*\{[^}]*position:\s*absolute[^}]*clip:/)
  })
})
