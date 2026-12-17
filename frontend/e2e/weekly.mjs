// The weekly flow against the real backend (--real; there is no stand-in): Home's to-do card, the
// scouting report before a game, the summary after it, and undoing the last sim. Starts a Classic
// career at Michigan in slot 2 (unless the server has one loaded) and plays on to the week of its next
// game. Then on a computer (1400×900) and on a phone (375×812, touch):
// - Home: the to-do card ("This week", or "All set"); "Keep my plan" takes the game-plan item away
//   (checked against GET /api/todo); every item links to its page;
// - the scouting report beside the coming game: the coordinators' tips, and the full report on a tap;
// - Sim: the summary shows the player of the game, the key stats and the ranking line;
// - "Undo this sim" asks first, then puts the career back (the API's date goes back) and lands on Home;
// - a played game's page shows its summary; Settings has Undo last sim.
// On the phone nothing is wider than the screen and every tap target is at least 44 px. Saves
// screenshots.
// Usage: node e2e/weekly.mjs [base url] [screenshot dir] --real
import os from 'node:os'
import path from 'node:path'

import { chromium, devices } from 'playwright'

import { target } from './target.mjs'

const args = process.argv.slice(2)
if (!args.includes('--real')) {
  console.log('weekly.mjs plays a career on the server: run it with --real')
  process.exit(0)
}
const [baseArg, outArg] = args.filter((a) => !a.startsWith('--'))
const base = await target(baseArg)
const out = outArg || os.tmpdir()
const api = async (route, init) => {
  const response = await fetch(new URL(`/api${route}`, base), init)
  if (!response.ok) throw new Error(`${init?.method ?? 'GET'} /api${route}: ${response.status} ${await response.text()}`)
  return response.json()
}
const json = (method, body) => ({ method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })

const world = await api('/world')
if (!world.built) {
  console.log("the world isn't built (cfbcoach build-world): skipping weekly")
  process.exit(0)
}
if (!(await fetch(new URL('/api/career', base))).ok) {
  await api('/career/new', json('POST', { slot: 2, mode: 'classic', team: 'michigan', coach: 'Dale Pruitt' }))
  console.log('started a Classic career at Michigan in slot 2')
}

/** On to the week of the user's next game (watch or sim it from Home). */
async function toGameWeek() {
  for (let i = 0; i < 6; i++) {
    const d = await api('/dashboard')
    if (d.next_game && d.career.phase === 'regular' && d.next_game.week === d.career.week) return d
    await api('/career/advance', json('POST', { to: 'week' }))
  }
  throw new Error('never reached a game week')
}

const errors = []
const check = (ok, problem) => ok || errors.push(problem)
const shots = []

async function open(size, options) {
  const browser = await chromium.launch()
  const page = await (await browser.newContext(options)).newPage()
  page.on('pageerror', (e) => errors.push(`${size}: ${e.message}`))
  const expected = (m) => m.text().includes('409') && m.location().url.endsWith('/api/career')
  page.on('console', (m) => m.type() === 'error' && !expected(m) && errors.push(`${size}: ${m.text()} (${m.location().url})`))
  return { browser, page }
}

const settle = (page) => page.evaluate(() => Promise.all(document.getAnimations().map((a) => a.finished))).catch(() => undefined)
const shoot = async (page, name, full = false) => {
  await settle(page)
  const file = path.join(out, `cfbcoach-weekly-${name}.png`)
  await page.screenshot({ path: file, fullPage: full })
  shots.push(file)
}

/** On a phone: the page never scrolls sideways; every tap target is at least 44 px. */
async function fits(page, where) {
  await settle(page)
  const [scroll, inner] = await page.evaluate(() => [document.scrollingElement.scrollWidth, window.innerWidth])
  check(scroll <= inner, `phone, ${where}: the page is ${scroll}px wide on a ${inner}px screen`)
  const small = await page.evaluate(() =>
    [...document.querySelectorAll('.cc-todo a[href], .cc-todo button, .cc-scout a[href], .cc-scout summary, .cc-postgame a[href], .cc-undo-link')]
      .filter((el) => el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden')
      .map((el) => [el, el.getBoundingClientRect()])
      .filter(([el, box]) => box.height < 44 && !el.closest('.cc-postgame-pog-name, .cc-postgame-injuries'))
      .map(([el, box]) => `"${(el.getAttribute('aria-label') || el.textContent || el.tagName).trim().slice(0, 40)}" is ${box.width.toFixed(1)}×${box.height.toFixed(1)}`),
  )
  for (const problem of small) errors.push(`phone, ${where}: ${problem}`)
}

async function home(page, size, phone) {
  const where = (step) => `${size}, home: ${step}`
  await toGameWeek()
  await page.goto(new URL('/', base).href)
  await page.locator('.cc-todo').first().waitFor({ timeout: 30_000 })
  const todo = await api('/todo')
  if (todo.items.length === 0) {
    check(await page.getByText('All set for this week').isVisible(), where('no items, but no "All set"'))
  } else {
    const links = await page.locator('.cc-todo-link').count()
    check(links === todo.items.length, where(`${links} items shown, the API has ${todo.items.length}`))
  }
  const keep = page.getByRole('button', { name: 'Keep my plan' })
  if (await keep.count()) {
    await keep.click()
    await page.waitForResponse((r) => r.url().endsWith('/api/todo/plan-checked'))
    const after = await api('/todo')
    check(!after.items.some((i) => i.key === 'plan'), where('the plan item is still there after "Keep my plan"'))
  }
  // The scouting report beside the coming game
  const scout = page.locator('.cc-scout').first()
  await scout.waitFor({ timeout: 30_000 })
  check((await scout.locator('.cc-scout-tips li').count()) > 0, where('no coordinator tips'))
  await scout.locator('summary').click()
  const report = await api('/scouting')
  check(await scout.getByText(report.opponent.school).first().isVisible(), where(`the report doesn't name ${report.opponent.school}`))
  if (phone) await fits(page, 'home with the scouting report open')
  await shoot(page, `${size}-home`, true)
  console.log(`${size}: ${todo.items.length} to-do items; scouting ${report.opponent.school}: ${report.suggestions.map((s) => s.text).join(' / ')}`)
}

async function simAndUndo(page, size, phone) {
  const where = (step) => `${size}, sim and undo: ${step}`
  const before = (await toGameWeek()).career
  await page.goto(new URL('/', base).href)
  await page.locator('.cc-todo').first().waitFor({ timeout: 30_000 })
  await page.getByRole('button', { name: 'Sim', exact: true }).first().click()
  await page.getByText('Player of the game').first().waitFor({ timeout: 60_000 })
  check((await page.locator('.cc-postgame-stats tbody tr').count()) >= 3, where('fewer than 3 key stats'))
  check(await page.locator('.cc-postgame-rank').first().isVisible(), where('no ranking line'))
  if (phone) await fits(page, 'the sim summary')
  await shoot(page, `${size}-summary`)
  const played = (await api('/dashboard')).last_game
  await page.getByRole('button', { name: 'Undo this sim' }).click()
  await page.getByText('Undo the last sim?').waitFor()
  await shoot(page, `${size}-undo-confirm`)
  await Promise.all([page.waitForResponse((r) => r.url().endsWith('/api/undo') && r.request().method() === 'POST'), page.getByRole('button', { name: 'Undo sim' }).click()])
  await page.waitForURL((url) => url.pathname === '/')
  const back = (await api('/dashboard')).career
  check(back.game_date === before.game_date, where(`after undo the date is ${back.game_date}, not ${before.game_date}`))
  // Sim again with the API; the game's page has its summary
  await api('/career/advance', json('POST', { to: 'user_game' }))
  const last = (await api('/dashboard')).last_game
  check(!!last, where('no last game after simming again'))
  if (last) {
    await page.goto(new URL(`/games/${last.game_id}`, base).href)
    await page.getByText('Player of the game').first().waitFor({ timeout: 30_000 })
    if (phone) await fits(page, 'game page')
    await shoot(page, `${size}-game`)
  }
  await page.goto(new URL('/settings', base).href)
  await page.getByRole('button', { name: 'Undo last sim' }).waitFor()
  await shoot(page, `${size}-settings`)
  console.log(`${size}: simmed ${played?.game_id ?? '?'}, undid it back to ${back.game_date}, simmed again`)
}

const runs = [
  ['desktop', { viewport: { width: 1400, height: 900 } }, false],
  ['phone', { ...devices['iPhone 13'], viewport: { width: 375, height: 812 } }, true],
]
for (const [size, options, phone] of runs) {
  const { browser, page } = await open(size, options)
  try {
    for (const step of [home, simAndUndo]) {
      try {
        await step(page, size, phone)
      } catch (e) {
        errors.push(`${size}, ${step.name}: ${e.message.split('\n')[0]}`)
        await shoot(page, `${size}-${step.name}-failed`).catch(() => undefined)
      }
    }
  } finally {
    await browser.close()
  }
}

console.log(errors.length ? `ERRORS:\n${errors.join('\n')}` : `weekly OK on a computer and a phone (the real backend), no browser errors; screenshots: ${shots.join(' ')}`)
if (errors.length) process.exit(1)
