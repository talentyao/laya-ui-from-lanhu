import fs from 'node:fs'
import path from 'node:path'
import os from 'node:os'
import { chromium, type BrowserContext } from 'playwright'

// cookie 持久化存储目录和文件路径
const COOKIE_DIR = path.join(os.homedir(), '.lanhu-mcp')
const COOKIE_FILE = path.join(COOKIE_DIR, 'cookie.json')
// 指向系统 Edge User Data 的 junction：路径不是默认目录（Edge 才允许开 remote debugging），
// 但数据仍是系统 profile —— 与系统浏览器共享登录态，不会两边互踢。
const EDGE_PROFILE_LINK = path.join(COOKIE_DIR, 'edge-profile-link')

// 存储 cookie 的数据结构
interface StoredCookie {
  cookie: string
  updatedAt: string
  /** 登录时从系统 Edge 实测的 navigator.userAgent（缺失时按本机 Edge 版本构造） */
  userAgent?: string
}

/**
 * 从本地文件加载缓存的 cookie。
 * 文件不存在或解析失败时返回 null。
 */
export function loadCookie(): string | null {
  try {
    if (!fs.existsSync(COOKIE_FILE)) return null
    const data: StoredCookie = JSON.parse(fs.readFileSync(COOKIE_FILE, 'utf-8'))
    return data.cookie || null
  } catch {
    return null
  }
}

/**
 * 将 cookie 字符串持久化到本地文件。
 */
function saveCookie(cookie: string, userAgent?: string): void {
  if (!fs.existsSync(COOKIE_DIR)) {
    fs.mkdirSync(COOKIE_DIR, { recursive: true })
  }
  const data: StoredCookie = { cookie, updatedAt: new Date().toISOString() }
  if (userAgent) data.userAgent = userAgent
  fs.writeFileSync(COOKIE_FILE, JSON.stringify(data, null, 2), 'utf-8')
}

/** 按本机 Edge 安装版本构造与系统浏览器一致的 UA（Edge 的 reduced UA 格式） */
function systemEdgeUserAgent(): string | null {
  try {
    const bases = [
      path.join(process.env['ProgramFiles(x86)'] || 'C:\\Program Files (x86)', 'Microsoft', 'Edge', 'Application'),
      path.join(process.env['ProgramFiles'] || 'C:\\Program Files', 'Microsoft', 'Edge', 'Application'),
    ]
    let version: string | null = null
    for (const base of bases) {
      if (!fs.existsSync(base)) continue
      const vers = fs.readdirSync(base).filter((n) => /^\d+\.\d+\.\d+\.\d+$/.test(n))
      if (vers.length) {
        vers.sort((a, b) => {
          const pa = a.split('.').map(Number), pb = b.split('.').map(Number)
          for (let i = 0; i < 4; i++) if (pa[i] !== pb[i]) return pb[i] - pa[i]
          return 0
        })
        version = vers[0]
        break
      }
    }
    if (!version) return null
    const major = version.split('.')[0]
    if (process.platform === 'darwin') {
      return `Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/${major}.0.0.0 Safari/537.36 Edg/${major}.0.0.0`
    }
    return `Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/${major}.0.0.0 Safari/537.36 Edg/${major}.0.0.0`
  } catch {
    return null
  }
}

/**
 * 当前浏览器 UA：优先用登录时从系统 Edge 实测记录的值，其次按本机 Edge 版本构造。
 */
export function getUserAgent(): string {
  try {
    if (fs.existsSync(COOKIE_FILE)) {
      const d: StoredCookie = JSON.parse(fs.readFileSync(COOKIE_FILE, 'utf-8'))
      if (d.userAgent) return d.userAgent
    }
  } catch { /* ignore */ }
  return systemEdgeUserAgent() ||
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0'
}

/** 系统 Edge 的用户数据目录 */
function systemEdgeUserDataDir(): string | null {
  if (process.platform === 'win32') {
    const local = process.env.LOCALAPPDATA || path.join(os.homedir(), 'AppData', 'Local')
    const dir = path.join(local, 'Microsoft', 'Edge', 'User Data')
    return fs.existsSync(dir) ? dir : null
  }
  if (process.platform === 'darwin') {
    const dir = path.join(os.homedir(), 'Library', 'Application Support', 'Microsoft Edge')
    return fs.existsSync(dir) ? dir : null
  }
  const dir = path.join(os.homedir(), '.config', 'microsoft-edge')
  return fs.existsSync(dir) ? dir : null
}

/**
 * 确保有一个指向系统 Edge User Data 的 junction（仅 Windows）。
 * Edge/Chromium 拒绝在默认 User Data 目录上开启 remote debugging：
 *   "DevTools remote debugging requires a non-default data directory."
 * 通过 junction 换一个非默认路径访问同一份数据，既绕过限制又真正共享系统登录态。
 */
function ensureEdgeProfileDir(): string {
  const src = systemEdgeUserDataDir()
  if (!src) {
    throw new Error('未找到系统 Edge 用户数据目录，请确认已安装 Microsoft Edge 并启动过')
  }
  if (process.platform !== 'win32') return src

  try {
    const st = fs.lstatSync(EDGE_PROFILE_LINK)
    if (!st.isSymbolicLink()) {
      throw new Error('路径已存在且不是 junction：' + EDGE_PROFILE_LINK)
    }
    fs.rmdirSync(EDGE_PROFILE_LINK) // 只删 junction 链接本身，不动目标数据
  } catch (e: any) {
    if (e && e.code !== 'ENOENT') throw e
  }
  fs.mkdirSync(COOKIE_DIR, { recursive: true })
  fs.symlinkSync(src, EDGE_PROFILE_LINK, 'junction')
  return EDGE_PROFILE_LINK
}

/**
 * 用系统 Edge + 系统 Edge 的用户数据目录（经 junction）打开蓝湖，
 * 引导用户手动登录，登录成功后提取 cookie 并保存到本地文件。
 */
export async function loginAndGetCookie(): Promise<string> {
  const channel = process.env.LANHU_BROWSER_CHANNEL || 'msedge'
  const profileDir = ensureEdgeProfileDir()
  let context: BrowserContext
  try {
    context = await chromium.launchPersistentContext(profileDir, { channel, headless: false })
  } catch (err: any) {
    const msg = String(err?.message || err).split('\n')[0]
    throw new Error(`启动系统 Edge 失败：${msg}（若系统 Edge 正在运行，请先关闭所有 Edge 窗口后重试）`)
  }

  try {
    const page = await context.newPage()
    await page.goto('https://lanhuapp.com/web/', { waitUntil: 'domcontentloaded', timeout: 30_000 })

    // 等用户登录完成：进入蓝湖主站的项目页（#/item），而不是刚 goto 的 /web/ 或 SSO 页
    // （注意：刚 goto 时 URL 就是 /web/，所以不能用「非 /sso」当判据，否则会立刻误判成功）
    await page.waitForURL(
      (url) =>
        url.hostname.endsWith('lanhuapp.com') &&
        url.pathname.startsWith('/web') &&
        (url.hash.startsWith('#/item') || url.search.includes('pathName=')),
      { timeout: 300_000 },
    )
    await page.waitForTimeout(2000)

    const cookies = await context.cookies('https://lanhuapp.com')
    const cookieStr = cookies.map((c) => `${c.name}=${c.value}`).join('; ')
    if (!cookieStr) throw new Error('登录失败: 未获取到 cookie')
    const userAgent = await page.evaluate(() => navigator.userAgent).catch(() => '')
    saveCookie(cookieStr, userAgent || undefined)
    return cookieStr
  } finally {
    try { await context.close() } catch { /* ignore */ }
  }
}

/**
 * 获取有效的 cookie。优先返回缓存的 cookie，
 * 如果没有则启动浏览器登录流程。
 */
export async function ensureCookie(): Promise<string> {
  const cached = loadCookie()
  if (cached) return cached
  return loginAndGetCookie()
}

/**
 * 清除已存储的 cookie，下次请求时会触发重新登录。
 */
export function clearCookie(): void {
  if (fs.existsSync(COOKIE_FILE)) {
    fs.unlinkSync(COOKIE_FILE)
  }
}
