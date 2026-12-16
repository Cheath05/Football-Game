// The calendar, Continue's "Sim to" days and the start page, against the real season backend (--real):
// on a computer (1400×900), a new Classic career at Georgia in slot 1 picked from the school dropdown
// (FBS only, strongest first, the school shown below it) with the start's progress bar and its stage;
// then Continue's menu offers the key days ahead and "My next game day" stops on his game day; the
// Calendar page (from the side menu) shows the month, his game, the stripes and legend and Up next;
// tapping a coming day sims to its morning; a day after National Signing Day offers Start next season
// instead. Then on a phone (375×812, touch): the compact month and a day's sheet, Continue's menu, and
// the new-career school dropdown: nothing wider than the screen, every tap target at least 44 px.
// Needs an empty throwaway server (no career loaded, slot 1 free): it refuses :8400.
// Usage: node e2e/calendar.mjs [base url] [screenshot dir] --real
import os from 'node:os'
import path from 'node:path'

import { chromium, devices } from 'playwright'

import { target } from './target.mjs'

const args = process.argv.slice(2)
if (!args.includes('--real')) {
  console.log('calendar.mjs plays a real career on the server: run it with --real')
  process.exit(0)
}
const [baseArg, outArg] = args.filter((a) => !a.startsWith('--'))
const base = await target(baseArg)
const out = outArg || os.tmpdir()
const world = await (await fetch(new URL('/api/world', base))).json()
if (!world.built) {
  console.log("the world isn't built (cfbcoach build-world): skipping the calendar")
  process.exit(0)
}
if ((await fetch(new URL('/api/career', base))).ok) {
  console.error('ERRORS:\nthe server already has a career loaded: this starts a new one in slot 1 of an empty throwaway server')
  process.exit(1)
}

const errors = []
const check = (ok, problem) => ok || errors.push(problem)
const shots = []
const api = async (p) => (await fetch(new URL(`/api${p}`, base))).json()
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const shows = (locator) => locator.waitFor({ timeout: 5000 }).then(() => true, () => false)

async function open(size, options) {
  const browser = await chromium.launch()
  const page = await (await browser.newContext(options)).newPage()
  page.on('pageerror', (e) => errors.push(`${size}: ${e.message}`))
  const expected = (m) => m.text().includes('409') && m.location().url.endsWith('/api/career')
  page.on('console', (m) => m.type() === 'error' && !expected(m) && errors.push(`${size}: ${m.text()} (${m.location().url})`))
  return { browser, page }
}

const settle = (page) => page.evaluate(() => Promise.all(document.getAnimations().map((a) => a.finished))).catch(() => undefined)
const shoot = async (page, name, full = false, still = true) => {
  if (still) await settle(page) // (a striped progress bar never stops moving)
  const file = path.join(out, `cfbcoach-cal-${name}.png`)
  await page.screenshot({ path: file, fullPage: full })
  shots.push(file)
}

/** On a phone: the page never scrolls sideways; every tap target is at least 44 px. */
async function fits(page, where) {
  await settle(page)
  const [scroll, inner] = await page.evaluate(() => [document.scrollingElement.scrollWidth, window.innerWidth])
  check(scroll <= inner, `phone, ${where}: the page is ${scroll}px wide on a ${inner}px screen`)
  const small = await page.evaluate(() =>
    [...document.querySelectorAll('button, a[href], input, select, textarea, summary, [role="button"], [role="radio"], [role="option"], [role="menuitem"]')]
      .filter((el) => el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden')
      .map((el) => [el, el.getBoundingClientRect()])
      .filter(([, box]) => box.width < 44 || box.height < 44)
      .map(([el, box]) => `"${(el.getAttribute('aria-label') || el.textContent || el.tagName).trim().slice(0, 40)}" is ${box.width.toFixed(1)}×${box.height.toFixed(1)}`),
  )
  for (const problem of small) errors.push(`phone, ${where}: ${problem}`)
}

/** Waits until the career's date is ``day`` and no advance is running (the API answers again). */
async function waitForDate(day, seconds = 300) {
  for (let i = 0; i < seconds * 2; i++) {
    const career = await api('/career').catch(() => null)
    if (career?.meta?.career?.game_date === day) return true
    await sleep(500)
  }
  return false
}

/** Closes the advance summary if it opened. */
async function closeSummary(page) {
  const done = page.getByRole('dialog').getByRole('button', { name: 'Done' })
  if (await done.isVisible().catch(() => false)) await done.click()
}

/** The new-career flow up to the school dropdown, open. */
async function toSchool(page, slot) {
  await page.getByRole('button', { name: `New career in slot ${slot}` }).click()
  const flow = page.getByRole('dialog')
  await flow.getByRole('radio', { name: /^Classic/ }).click()
  await flow.getByRole('button', { name: 'Next' }).click()
  const box = flow.getByRole('combobox', { name: 'School' })
  await box.click()
  await page.getByRole('option').first().waitFor()
  return { flow, box }
}

const pickGeorgia = async (page, box) => {
  await box.fill('georgia')
  await page.getByRole('option').filter({ has: page.locator('.cc-team-select-name', { hasText: /^Georgia$/ }) }).click()
}

// --- A computer -----------------------------------------------------------------------------------
const desk = await open('desktop', { viewport: { width: 1400, height: 900 } })
try {
  const page = desk.page
  await page.goto(new URL('/', base).href)
  const { flow, box } = await toSchool(page, 1)
  const details = await page.locator('.cc-team-select-detail').allTextContents()
  check(details.length > 100 && details.length < 160, `desktop, school: ${details.length} schools offered (FBS only)`)
  const ovr = details.map((d) => Number(/OVR (\d+)/.exec(d)?.[1] ?? -1))
  check(ovr.every((v, i) => v >= 0 && (i === 0 || v <= ovr[i - 1])), `desktop, school: not strongest first (${ovr.slice(0, 8).join(', ')}…)`)
  check(details.every((d) => /^.+ · OVR \d+ · PRS \d+$/.test(d)), `desktop, school: an option lacks its conference, rating or prestige (${details.find((d) => !/^.+ · OVR \d+ · PRS \d+$/.test(d))})`)
  await shoot(page, 'desktop-school-open')
  await pickGeorgia(page, box)
  const picked = flow.getByTestId('picked-school')
  await picked.waitFor()
  check((await picked.textContent())?.includes('Georgia') && (await picked.textContent())?.includes('SEC'), `desktop, school: the picked card says "${await picked.textContent()}"`)
  await shoot(page, 'desktop-school-picked')
  await flow.getByRole('button', { name: 'Next' }).click()
  await flow.getByRole('textbox', { name: 'Your name' }).fill('Casey Morgan')
  await flow.getByRole('button', { name: 'Next' }).click()
  const started = Date.now()
  await flow.getByRole('button', { name: 'Start career' }).click()
  // The progress bar, with the stage it's on.
  const progress = flow.getByTestId('start-progress')
  await progress.waitFor({ timeout: 10_000 })
  let stage = ''
  for (let i = 0; i < 100 && !/\(([2-9]) of \d+\)/.test(stage); i++) {
    stage = (await progress.textContent().catch(() => '')) ?? stage
    if (!/\(([2-9]) of \d+\)/.test(stage)) await sleep(50)
  }
  check(/… \(\d+ of 8\)/.test(stage), `desktop, starting: the progress says "${stage}", not a stage`)
  await shoot(page, 'desktop-start-progress', false, false)
  await page.locator('.cc-home-banner').waitFor({ timeout: 60_000 })
  console.log(`the career started in ${((Date.now() - started) / 1000).toFixed(1)} s; a stage seen: "${stage}"`)

  // Continue's menu: the key days ahead; "My next game day" stops on it.
  const cal = await api('/calendar')
  const keys = cal.targets.map((t) => t.key)
  check(['next-game', 'early-signing', 'selection', 'portal', 'signing-day'].every((k) => keys.includes(k)), `desktop, calendar targets: ${keys.join(', ')}`)
  const hero = page.locator('.cc-home-continue')
  await hero.getByRole('button', { name: 'More ways to continue' }).click()
  for (const label of ['My next game day', 'Early signing period', 'Selection day', 'Transfer portal opens', 'National Signing Day']) {
    check(await shows(page.getByRole('menuitem', { name: new RegExp(`^${label}`) })), `desktop, Continue's menu: no "${label}"`)
  }
  await shoot(page, 'desktop-continue-menu')
  const nextGame = cal.targets.find((t) => t.key === 'next-game').date
  await page.getByRole('menuitem', { name: /^My next game day/ }).click()
  check(await waitForDate(nextGame), `desktop, sim to my next game day: the career never reached ${nextGame}`)
  await page.locator('.cc-home-banner').waitFor()
  await sleep(800)
  await closeSummary(page)
  const dash = await api('/dashboard')
  check(dash.game_day === true && dash.next_game?.date === nextGame, `desktop, sim to my next game day: no game day waiting on ${nextGame} (game_day ${dash.game_day})`)
  await shoot(page, 'desktop-home-game-day')

  // The Calendar page, from the side menu.
  await page.locator('.mantine-AppShell-navbar').getByText('Calendar', { exact: true }).click()
  await page.waitForURL((u) => u.pathname === '/calendar')
  await page.locator('.cc-cal-day[data-today]').waitFor({ timeout: 30_000 })
  const today = await page.locator('.cc-cal-day[data-today]').getAttribute('data-date')
  check(today === nextGame, `desktop, calendar: today is ${today}, not ${nextGame}`)
  check((await page.locator('.cc-cal-day[data-today] .cc-cal-chip').count()) === 1, 'desktop, calendar: no game chip on today, his game day')
  check((await page.locator('.cc-cal-next-row').count()) >= 4, 'desktop, calendar: the Up next list is short')
  check((await page.locator('.cc-cal-legend .cc-cal-key').count()) >= 3, 'desktop, calendar: no legend')
  await shoot(page, 'desktop-calendar')
  // December: the title games, selection day, early signing and the bowls and playoff, striped.
  await page.goto(new URL('/calendar?month=2026-12', base).href)
  await page.getByTestId('calendar-month').filter({ hasText: 'December 2026' }).waitFor()
  check((await page.locator('.cc-cal-stripes').count()) >= 10, 'desktop, calendar December: few key-date stripes')
  for (const label of ['Selection day', 'Early signing period', 'Bowl season']) check((await page.locator('.cc-cal-label', { hasText: label }).count()) >= 1, `desktop, calendar December: no "${label}"`)
  await shoot(page, 'desktop-calendar-december')
  // A day after National Signing Day: the next season instead.
  await page.goto(new URL('/calendar?month=2027-04', base).href)
  await page.locator('.cc-cal-day[data-date="2027-04-24"]').click()
  const sheet = page.getByRole('dialog')
  await sheet.getByText('NFL Draft', { exact: true }).waitFor()
  check(await sheet.getByTestId('calendar-next-season').isVisible(), 'desktop, the draft day: no "Start next season"')
  check(!(await sheet.getByTestId('calendar-sim').count()), 'desktop, the draft day: it offers to sim to it')
  await shoot(page, 'desktop-calendar-draft')
  await page.keyboard.press('Escape')

  // Tap a coming day: the Sunday a week on (no game of his), simmed to its morning.
  const sunday = new Date(`${nextGame}T12:00:00Z`)
  sunday.setUTCDate(sunday.getUTCDate() + ((7 - sunday.getUTCDay()) % 7) + 7)
  const day = sunday.toISOString().slice(0, 10)
  await page.goto(new URL(`/calendar?month=${day.slice(0, 7)}`, base).href)
  await page.locator(`.cc-cal-day[data-date="${day}"]`).click()
  await page.getByRole('dialog').getByTestId('calendar-sim').click()
  check(await waitForDate(day), `desktop, sim to ${day}: the career never got there`)
  await sleep(800)
  await closeSummary(page)
  const schedule = await api('/schedule')
  const before = schedule.games.filter((g) => g.date < day)
  const after = schedule.games.filter((g) => g.date >= day)
  check(before.length >= 2 && before.every((g) => g.status === 'final'), `desktop, sim to ${day}: his games before it aren't all played`)
  check(after.every((g) => g.status === 'scheduled'), `desktop, sim to ${day}: a game on or after it was played`)
  await page.goto(new URL('/calendar', base).href)
  await page.locator(`.cc-cal-day[data-today][data-date="${day}"]`).waitFor({ timeout: 30_000 })
  check((await page.locator('.cc-cal-chip[data-outcome]').count()) >= 1, 'desktop, calendar: no results on the played games')
  await shoot(page, 'desktop-calendar-after')
} catch (e) {
  errors.push(`desktop: ${e instanceof Error ? e.message : String(e)}`)
}
await desk.browser.close()

// --- A phone --------------------------------------------------------------------------------------
const phone = await open('phone', { ...devices['iPhone 13'], viewport: { width: 375, height: 812 } })
try {
  const page = phone.page
  await page.goto(new URL('/calendar', base).href)
  await page.locator('.cc-cal-day[data-today]').waitFor({ timeout: 30_000 })
  await fits(page, 'calendar')
  await shoot(page, 'phone-calendar', true)
  await page.goto(new URL('/calendar?month=2026-12', base).href)
  await page.getByTestId('calendar-month').filter({ hasText: 'December 2026' }).waitFor()
  await fits(page, 'calendar December')
  await shoot(page, 'phone-calendar-december', true)
  // A coming day with his game: its sheet.
  const cal = await api('/calendar')
  const game = cal.games.find((g) => g.status === 'scheduled' && g.date > cal.today)
  await page.goto(new URL(`/calendar?month=${game.date.slice(0, 7)}`, base).href)
  await page.locator(`.cc-cal-day[data-date="${game.date}"]`).click()
  const sheet = page.getByRole('dialog')
  await sheet.getByTestId('calendar-sim').waitFor()
  check((await sheet.textContent())?.includes('Watch or Sim'), 'phone, a game day: the sheet doesn\'t say his game waits')
  await fits(page, 'calendar day sheet')
  await shoot(page, 'phone-calendar-day')
  await page.keyboard.press('Escape')
  // More: the Calendar is in the sheet.
  await page.getByRole('navigation', { name: 'Main' }).getByRole('button', { name: 'More' }).click()
  check(await shows(page.getByRole('dialog').getByRole('button', { name: 'Calendar', exact: true })), 'phone: no Calendar under More')
  await page.keyboard.press('Escape')
  // Continue's menu on Home.
  await page.goto(new URL('/', base).href)
  await page.locator('.cc-home-banner').waitFor({ timeout: 30_000 })
  await page.locator('.cc-home-continue').getByRole('button', { name: 'More ways to continue' }).click()
  await page.getByRole('menuitem', { name: /^National Signing Day/ }).waitFor()
  await fits(page, "Continue's menu")
  await shoot(page, 'phone-continue-menu')
  await page.keyboard.press('Escape')
  // The new-career school dropdown (slot 2, not started).
  await page.goto(new URL('/start', base).href)
  const { flow, box } = await toSchool(page, 2)
  await fits(page, 'new career: the school dropdown')
  await shoot(page, 'phone-school-open')
  await pickGeorgia(page, box)
  await flow.getByTestId('picked-school').waitFor()
  await fits(page, 'new career: the school picked')
  await shoot(page, 'phone-school-picked')
} catch (e) {
  errors.push(`phone: ${e instanceof Error ? e.message : String(e)}`)
}
await phone.browser.close()

console.log(errors.length ? `ERRORS:\n${errors.join('\n')}` : `calendar OK on a computer and a phone (a real career), no browser errors; screenshots: ${shots.join(' ')}`)
if (errors.length) process.exit(1)
