// A play-through sweep against the real backend (--real; there is no stand-in): every page of a
// career at each point of a season, on a phone (440×956, the iPhone 17 Pro Max, touch) with a
// computer (1400×900) spot-check. Starts a Classic career through the new-career flow in a free
// slot (else slot 3, cleared), then visits every page in the preseason, at the regular season's end
// (from Continue's menu), in the offseason after the CFP final and in the next preseason, and last
// a Coach career's pages (it replaces the Classic one in the same slot). On every page: no page or
// console errors, no failed request (4xx/5xx, bar the 409 for no career), no "Something went wrong",
// nothing wider than the screen and every tap target at least 44 px (the player of the game's name
// on a game report excepted, as in weekly.mjs). On the way it checks what earlier sweeps found:
// - the preseason poll has no moves (every team "NR" before);
// - at the regular season's end, before the title games are set, Home doesn't say the season is
//   over, and the projected bracket's dates stay on one line;
// - the final AP and Coaches polls put the national champion first;
// - in the offseason Home's to-do has no depth chart or injury items (no game to play);
// - single-game records show the year a game was played (the playoff's January games, the next).
// API calls slower than 3 s are listed (not errors). Saves a screenshot of every page.
// Usage: node e2e/sweep.mjs [base url] [screenshot dir] --real
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'

import { chromium, devices } from 'playwright'

import { target } from './target.mjs'

const args = process.argv.slice(2)
if (!args.includes('--real')) {
  console.log('sweep.mjs plays a season on the server: run it with --real')
  process.exit(0)
}
const [baseArg, outArg] = args.filter((a) => !a.startsWith('--'))
const base = await target(baseArg)
const out = path.join(outArg || os.tmpdir(), 'cfbcoach-sweep')
fs.mkdirSync(out, { recursive: true })
const json = (method, body) => ({ method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
const api = async (route, init) => {
  const response = await fetch(new URL(`/api${route}`, base), init)
  if (!response.ok) throw new Error(`${init?.method ?? 'GET'} /api${route}: ${response.status} ${await response.text()}`)
  return response.json()
}

const world = await api('/world')
if (!world.built) {
  console.log("the world isn't built (cfbcoach build-world): skipping the sweep")
  process.exit(0)
}
// A free slot of the throwaway server, or slot 3 (target.mjs: its saves are temporary).
const slot = ((await api('/saves')).slots.find((s) => !s.has_save) ?? { slot: 3 }).slot
await fetch(new URL(`/api/saves/${slot}`, base), { method: 'DELETE' })

const errors = []
const check = (ok, problem) => ok || errors.push(problem)
const slow = []
let shots = 0

const PHONE = { ...devices['iPhone 13'], viewport: { width: 440, height: 956 } }
const COMPUTER = { viewport: { width: 1400, height: 900 } }

async function open(size, options) {
  const browser = await chromium.launch()
  const page = await (await browser.newContext(options)).newPage()
  page.on('pageerror', (e) => errors.push(`${size}: ${e.message}`))
  // With no career loaded, the page's request for one gets a 409, as intended.
  const expected = (url, status) => status === 409 && url.endsWith('/api/career')
  page.on('console', (m) => m.type() === 'error' && !(m.text().includes('409') && m.location().url.endsWith('/api/career')) && errors.push(`${size}: ${m.text()} (${m.location().url})`))
  page.on('response', (r) => r.status() >= 400 && !expected(r.url(), r.status()) && errors.push(`${size}: ${r.status()} ${r.request().method()} ${r.url().replace(base, '/')}`))
  page.on('requestfinished', (r) => {
    const ms = r.timing().responseEnd
    if (r.url().includes('/api/') && ms > 3000) slow.push(`${Math.round(ms)} ms ${r.method()} ${r.url().replace(base, '/')}`)
  })
  return { browser, page }
}

const settle = (page) => page.evaluate(() => Promise.all(document.getAnimations().map((a) => a.finished))).catch(() => undefined)
const shoot = async (page, name) => {
  await settle(page)
  await page.screenshot({ path: path.join(out, `${String(++shots).padStart(3, '0')}-${name}.png`), fullPage: true }).catch(() => undefined)
}

/** On a phone: the page never scrolls sideways; every tap target is at least 44 px. */
async function fits(page, where) {
  await settle(page)
  const [scroll, inner] = await page.evaluate(() => [document.scrollingElement.scrollWidth, window.innerWidth])
  check(scroll <= inner, `phone, ${where}: the page is ${scroll}px wide on a ${inner}px screen`)
  const small = await page.evaluate(() =>
    [...document.querySelectorAll('button, a[href], input, select, textarea, summary, [role="button"], [role="radio"], [role="switch"], [role="tab"]')]
      .filter((el) => el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden' && !el.closest('.cc-postgame-pog-name'))
      .map((el) => [el, el.getBoundingClientRect()])
      .filter(([, box]) => box.width < 44 || box.height < 44)
      .map(([el, box]) => `"${(el.getAttribute('aria-label') || el.textContent || el.tagName).trim().slice(0, 40)}" is ${box.width.toFixed(1)}×${box.height.toFixed(1)}`),
  )
  for (const problem of [...new Set(small)].slice(0, 5)) errors.push(`phone, ${where}: ${problem}`)
}

/** Open a page and check it: loaded, no problem shown, and on a phone it fits. */
async function visit(page, where, route, phone) {
  await page.goto(new URL(route, base).href)
  await page.waitForLoadState('networkidle', { timeout: 30_000 }).catch(() => errors.push(`${where} ${route}: still loading after 30 s`))
  await page.locator('h1, h2').first().waitFor({ timeout: 15_000 }).catch(() => errors.push(`${where} ${route}: no heading`))
  const problem = await page.getByText(/^(Something went wrong|No connection)$/).count()
  check(problem === 0, `${where} ${route}: shows "Something went wrong"`)
  if (phone) await fits(page, `${where} ${route}`)
  await shoot(page, `${phone ? 'phone' : 'computer'}-${where}-${route.replace(/[/?=&]+/g, '_').replace(/^_|_$/g, '') || 'home'}`)
}

const PAGES = [
  '/', '/calendar', '/schedule', '/scoreboard', '/standings', '/rankings', '/rankings?poll=cfp', '/roster', '/roster?view=depth',
  '/playbook', '/recruiting', '/recruiting?tab=prospects', '/recruiting?tab=class', '/recruiting?tab=rankings', '/portal',
  '/portal?view=at-risk', '/portal?view=entrants', '/portal?view=offers', '/finances', '/staff', '/coach', '/history', '/leaders',
  '/alumni', '/awards', '/draft', '/records', '/hall-of-fame', '/postseason', '/settings', '/compare', '/world', '/exhibition',
]

/** Start a career through the new-career flow, a step at a time. */
async function newCareer(page, mode) {
  await page.goto(new URL('/start', base).href) // the start page, with or without a career loaded
  await page.getByRole('button', { name: `New career in slot ${slot}` }).click()
  const flow = page.getByRole('dialog')
  await flow.getByRole('radio', { name: mode === 'classic' ? /^Classic/ : /^Coach career/ }).click()
  await flow.getByRole('button', { name: 'Next' }).click()
  if (mode === 'classic') {
    await flow.getByRole('combobox', { name: 'School' }).fill('Oregon')
    await page.getByRole('option').filter({ has: page.locator('.cc-team-select-name', { hasText: /^Oregon$/ }) }).click()
  } else {
    await flow.getByRole('radiogroup', { name: 'Openings' }).getByRole('radio').first().click()
  }
  await fits(page, `new ${mode} career`)
  await flow.getByRole('button', { name: 'Next' }).click()
  await flow.getByRole('textbox', { name: 'Your name' }).fill('Sam Sweep')
  await flow.getByRole('button', { name: 'Next' }).click()
  await flow.getByRole('button', { name: 'Start career' }).click()
  await page.locator('.cc-home-banner').waitFor({ timeout: 120_000 })
}

/** Run Continue's menu item, and close the summary sheet when the sim is done. */
async function continueTo(page, label) {
  await page.goto(new URL('/', base).href)
  await page.locator('.cc-home-continue').getByRole('button', { name: 'More ways to continue' }).click()
  await page.getByRole('menuitem', { name: label }).click()
  const sheet = page.getByRole('dialog')
  await sheet.getByRole('button', { name: 'Done' }).waitFor({ timeout: 300_000 })
  check(!(await sheet.getByText('Couldn’t continue').count()), `${label}: ${await sheet.textContent()}`)
  await sheet.getByRole('button', { name: 'Done' }).click()
}

const phone = await open('phone', PHONE)
let season = null
try {
  const page = phone.page
  // --- The preseason ----------------------------------------------------------------------
  await newCareer(page, 'classic')
  season = (await api('/dashboard')).career.season
  console.log(`started a Classic career at Oregon in slot ${slot} (${season})`)
  for (const route of PAGES) await visit(page, 'preseason', route, true)
  await visit(page, 'preseason', '/rankings', true)
  const moves = await page.locator('.cc-poll-row .cc-move').allTextContents()
  check(moves.length === 25 && moves.every((m) => m.trim() === ''), `preseason poll: moves shown before any poll (${[...new Set(moves)].join(' ')})`)

  // --- The regular season's end -----------------------------------------------------------
  const started = Date.now()
  await continueTo(page, 'Sim to end of regular season')
  console.log(`the regular season simmed in ${((Date.now() - started) / 1000).toFixed(1)} s`)
  const post = await api('/postseason')
  const dash = await api('/dashboard')
  if (!dash.next_game && !post.cfp) {
    await page.goto(new URL('/', base).href)
    const next = page.getByRole('region', { name: 'Next game' }).or(page.locator('section[aria-labelledby="home-next"]'))
    await next.first().getByText(/^Nothing set yet/).waitFor({ timeout: 15_000 }).catch(() => undefined)
    check(!(await next.first().getByText('No more games this season.').count()), 'regular season end: Home says the season is over before the postseason is set')
    check((await next.first().getByText(/^Nothing set yet/).count()) === 1, 'regular season end: Home doesn’t say the postseason is still to be set')
  }
  for (const route of ['/', '/postseason', '/rankings?poll=cfp', '/standings', '/schedule', '/calendar', '/awards', '/leaders']) await visit(page, 'season-end', route, true)
  await visit(page, 'season-end', '/rankings?poll=cfp', true)
  const dates = await page.locator('.cc-bracket-when > span:first-child').evaluateAll((spans) => spans.map((s) => [s.textContent, s.getBoundingClientRect().height, parseFloat(getComputedStyle(s).lineHeight) || 16]))
  for (const [text, height, line] of dates) check(height < line * 1.6, `projected bracket: the date "${text}" wraps (${height.toFixed(0)} px)`)

  // --- The offseason ----------------------------------------------------------------------
  await api('/career/advance', json('POST', { to: 'season_end' }))
  const done = await api(`/postseason?season=${season}`)
  const champion = done.champions.national?.key
  for (const poll of ['ap', 'coaches']) {
    const final = await api(`/rankings?poll=${poll}&season=${season}`)
    check(final.rows[0]?.team.key === champion, `final ${poll} poll: #1 is ${final.rows[0]?.team.school}, not the national champion (${done.champions.national?.school})`)
  }
  const todo = await api('/todo')
  check(!todo.items.some((i) => i.kind === 'injury' || i.kind === 'depth'), `offseason to-do: ${todo.items.map((i) => i.title).join('; ')}`)
  for (const route of PAGES) await visit(page, 'offseason', route, true)
  await visit(page, 'offseason', '/records', true)
  const lines = await page.locator('.cc-honour-line').allTextContents()
  for (const line of lines.filter((l) => /\bJan \d+, \d{4}\b/.test(l))) {
    check(line.includes(`, ${season + 1}`), `records: a January game of the ${season} season reads "${line.trim()}"`)
  }

  // --- The next preseason -----------------------------------------------------------------
  await api('/career/advance', json('POST', { to: 'next_season' }))
  for (const route of ['/', '/roster', '/schedule', '/recruiting', '/portal', '/finances', '/history', '/rankings']) await visit(page, 'next-preseason', route, true)

  // --- A Coach career ---------------------------------------------------------------------
  await fetch(new URL(`/api/saves/${slot}`, base), { method: 'DELETE' })
  await newCareer(page, 'coach')
  console.log(`started a Coach career at ${(await api('/dashboard')).career.school} in slot ${slot}`)
  for (const route of ['/', '/coach', '/staff', '/finances', '/roster', '/recruiting', '/settings']) await visit(page, 'coach', route, true)
} catch (e) {
  errors.push(`phone: ${e.message.split('\n')[0]}`)
  await shoot(phone.page, 'phone-failed')
} finally {
  await phone.browser.close()
}

// --- A computer: a spot-check -------------------------------------------------------------
const computer = await open('computer', COMPUTER)
try {
  for (const route of ['/', '/standings', '/finances', '/coach', `/postseason?season=${season ?? ''}`, '/recruiting']) {
    await visit(computer.page, 'computer', route, false)
    const [scroll, inner] = await computer.page.evaluate(() => [document.scrollingElement.scrollWidth, window.innerWidth])
    check(scroll <= inner, `computer ${route}: the page is ${scroll}px wide on a ${inner}px screen`)
  }
} catch (e) {
  errors.push(`computer: ${e.message.split('\n')[0]}`)
} finally {
  await computer.browser.close()
}

if (slow.length) console.log(`slow API calls (over 3 s):\n${slow.join('\n')}`)
console.log(errors.length ? `ERRORS:\n${errors.join('\n')}` : `sweep OK: every page in the preseason, at the season's end, in the offseason and the next preseason, and a coach career's, on a phone and a computer, no browser errors; ${shots} screenshots in ${out}`)
if (errors.length) process.exit(1)
