// The postseason pages (M5) against the real season backend (--real; there is no stand-in): a new
// Classic career at Georgia in slot 1, "Sim to end of season" from Continue's menu, then on a computer
// (1400×900) Home in the offseason with its postseason card, the postseason (the national champion,
// the CFP bracket with its rounds, the title games, the bowls, the FCS playoff folded), the rankings'
// final poll, History (the champion and the season), the roster's Seasons. Then on a phone (375×812,
// touch) the same pages: nothing wider than the screen (the brackets scroll inside their own boxes)
// and every tap target at least 44 px. Last, "Start next season": the summary says who left and who
// joined, and Home is in the next preseason. Saves screenshots.
// Needs an empty throwaway server (no career loaded, slot 1 free): it refuses :8400.
// Usage: node e2e/postseason.mjs [base url] [screenshot dir] --real
import os from 'node:os'
import path from 'node:path'

import { chromium, devices } from 'playwright'

import { target } from './target.mjs'

const args = process.argv.slice(2)
if (!args.includes('--real')) {
  console.log('postseason.mjs plays a real season on the server: run it with --real')
  process.exit(0)
}
const [baseArg, outArg] = args.filter((a) => !a.startsWith('--'))
const base = await target(baseArg)
const out = outArg || os.tmpdir()
const world = await (await fetch(new URL('/api/world', base))).json()
if (!world.built) {
  console.log("the world isn't built (cfbcoach build-world): skipping the postseason")
  process.exit(0)
}
if ((await fetch(new URL('/api/career', base))).ok) {
  console.error('ERRORS:\nthe server already has a career loaded: this starts a new one in slot 1 of an empty throwaway server')
  process.exit(1)
}

const errors = []
const check = (ok, problem) => ok || errors.push(problem)
const shots = []
let season = null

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
  const file = path.join(out, `cfbcoach-post-${name}.png`)
  await page.screenshot({ path: file, fullPage: full })
  shots.push(file)
}

/** On a phone: the page never scrolls sideways; every tap target is at least 44 px. */
async function fits(page, where) {
  await settle(page)
  const [scroll, inner] = await page.evaluate(() => [document.scrollingElement.scrollWidth, window.innerWidth])
  check(scroll <= inner, `phone, ${where}: the page is ${scroll}px wide on a ${inner}px screen`)
  const small = await page.evaluate(() =>
    [...document.querySelectorAll('button, a[href], input, select, textarea, summary, [role="button"], [role="radio"]')]
      .filter((el) => el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden')
      .map((el) => [el, el.getBoundingClientRect()])
      .filter(([, box]) => box.width < 44 || box.height < 44)
      .map(([el, box]) => `"${(el.getAttribute('aria-label') || el.textContent || el.tagName).trim().slice(0, 40)}" is ${box.width.toFixed(1)}×${box.height.toFixed(1)}`),
  )
  for (const problem of small) errors.push(`phone, ${where}: ${problem}`)
}

/** The postseason, history and seasons pages, checked: what a finished season shows. */
async function seasonPages(page, size, phone) {
  const where = (step) => `${size}, ${step}`
  await page.goto(new URL(`/postseason?season=${season}`, base).href)
  await page.locator('.cc-champion').waitFor({ timeout: 30_000 })
  const champion = (await page.locator('.cc-champion .cc-team-banner-school').textContent())?.trim()
  const rounds = await page.getByRole('region', { name: 'Playoff bracket' }).locator('.cc-bracket-round').count()
  check(rounds >= 4, `${where('postseason')}: ${rounds} rounds in the CFP bracket`)
  check((await page.locator('.cc-bracket-team[data-won]').count()) > 0, `${where('postseason')}: no winners marked in the bracket`)
  check((await page.getByRole('region', { name: 'Bowls' }).locator('.cc-gc').count()) > 0, `${where('postseason')}: no bowls`)
  check((await page.getByRole('region', { name: 'Conference championships' }).locator('.cc-gc').count()) > 0, `${where('postseason')}: no title games`)
  const fcs = page.locator('details.cc-fold').filter({ hasText: 'FCS playoff' })
  check(!(await fcs.getAttribute('open')), `${where('postseason')}: the FCS bracket isn't folded`)
  if (phone) {
    const inner = await page.getByRole('region', { name: 'Playoff bracket' }).evaluate((el) => [el.scrollWidth, el.clientWidth])
    check(inner[0] > inner[1], `${where('postseason')}: the bracket doesn't scroll inside its box (${inner[0]} in ${inner[1]})`)
    await fits(page, 'postseason')
  }
  await shoot(page, `${size}-postseason`, !phone)
  await fcs.locator('summary').click()
  await fcs.locator('.cc-bracket-round').first().waitFor()
  if (phone) await fits(page, 'postseason, FCS open')

  await page.goto(new URL('/history', base).href)
  await page.locator('.cc-history-season').first().waitFor({ timeout: 30_000 })
  check((await page.locator('.cc-history-season').first().textContent())?.includes(champion ?? '?'), `${where('history')}: the ${season} champion (${champion}) isn't listed`)
  check((await page.locator('.cc-stat-table tbody tr').count()) >= 1, `${where('history')}: none of your seasons are listed`)
  await page.locator('.cc-history-season summary').first().click()
  await page.locator('.cc-history-season .cc-champs li').first().waitFor({ timeout: 30_000 })
  if (phone) await fits(page, 'history')
  await shoot(page, `${size}-history`, !phone)

  await page.goto(new URL('/roster', base).href)
  await page.getByRole('region', { name: 'Seasons' }).locator('tbody tr').first().waitFor({ timeout: 30_000 })
  if (phone) await fits(page, 'roster seasons')

  await page.goto(new URL('/rankings', base).href)
  await page.locator('.cc-poll-row').first().waitFor()
  const label = await page.getByRole('combobox', { name: 'Week' }).locator('option:checked').textContent()
  check(label === 'Final', `${where('rankings')}: the poll shown after the season is "${label}", not "Final"`)
  if (phone) await fits(page, 'rankings')
}

// --- A career to the season's end (a computer) ----------------------------------------------
const desk = await open('desktop', { viewport: { width: 1400, height: 900 } })
try {
  const page = desk.page
  await page.goto(new URL('/', base).href)
  await page.getByRole('button', { name: 'New career in slot 1' }).click()
  const flow = page.getByRole('dialog')
  await flow.getByRole('radio', { name: /^Classic/ }).click()
  await flow.getByRole('button', { name: 'Next' }).click()
  await flow.getByRole('combobox', { name: 'School' }).fill('Georgia')
  await page.getByRole('option').filter({ has: page.locator('.cc-team-select-name', { hasText: /^Georgia$/ }) }).click()
  await flow.getByRole('button', { name: 'Next' }).click()
  await flow.getByRole('textbox', { name: 'Your name' }).fill('Jordan Avery')
  await flow.getByRole('button', { name: 'Next' }).click()
  await flow.getByRole('button', { name: 'Start career' }).click()
  await page.locator('.cc-home-banner').waitFor({ timeout: 60_000 })
  season = Number((await (await fetch(new URL('/api/dashboard', base))).json()).career.season)

  const started = Date.now()
  await page.locator('.cc-home-continue').getByRole('button', { name: 'More ways to continue' }).click()
  await page.getByRole('menuitem', { name: 'Sim to end of season' }).click()
  const sheet = page.getByRole('dialog')
  await sheet.getByRole('button', { name: 'Done' }).waitFor({ timeout: 300_000 })
  console.log(`the ${season} season simmed in ${((Date.now() - started) / 1000).toFixed(1)} s`)
  check(!(await sheet.getByText('Couldn’t continue').count()), `desktop, sim to end of season: ${await sheet.textContent()}`)
  await sheet.getByRole('button', { name: 'Done' }).click()
  await page.locator('section[aria-labelledby="home-post"]').waitFor({ timeout: 30_000 })
  check((await page.locator('.cc-home-banner').textContent())?.includes('Offseason'), 'desktop, home: not in the offseason after the season ended')
  check(await page.locator('.cc-home-continue').getByRole('button', { name: /^Start next season/ }).isVisible(), 'desktop, home: no "Start next season"')
  await shoot(page, 'desktop-home-offseason')
  await seasonPages(page, 'desktop', false)
} catch (e) {
  errors.push(`desktop: ${e instanceof Error ? e.message : String(e)}`)
}

// --- The same pages on a phone ------------------------------------------------------------------
const phone = await open('phone', { ...devices['iPhone 13'], viewport: { width: 375, height: 812 } })
try {
  await phone.page.goto(new URL('/', base).href)
  await phone.page.locator('section[aria-labelledby="home-post"]').waitFor({ timeout: 30_000 })
  await fits(phone.page, 'home')
  await shoot(phone.page, 'phone-home-offseason')
  await seasonPages(phone.page, 'phone', true)
} catch (e) {
  errors.push(`phone: ${e instanceof Error ? e.message : String(e)}`)
}
await phone.browser.close()

// --- The next season (the computer) -----------------------------------------------------------
try {
  const page = desk.page
  await page.goto(new URL('/', base).href)
  await page.locator('.cc-home-continue').getByRole('button', { name: /^Start next season/ }).click()
  const sheet = page.getByRole('dialog')
  await sheet.getByRole('button', { name: 'Done' }).waitFor({ timeout: 120_000 })
  const left = await sheet.getByRole('heading', { name: /^Left the program/ }).textContent()
  const joined = await sheet.getByRole('heading', { name: /^The new class/ }).textContent()
  check(/\((\d+)\)/.exec(joined ?? '')?.[1] !== '0', `next season: the new class is empty (${joined})`)
  console.log(`next season: ${left}; ${joined}`)
  await shoot(page, 'desktop-rollover')
  await sheet.getByRole('button', { name: 'Done' }).click()
  await page.locator('.cc-home-banner').filter({ hasText: 'Preseason' }).waitFor({ timeout: 30_000 })
  check((await page.locator('.cc-home-banner').textContent())?.includes(String(season + 1)), `next season: Home isn't in ${season + 1}`)
} catch (e) {
  errors.push(`next season: ${e instanceof Error ? e.message : String(e)}`)
}
await desk.browser.close()

console.log(errors.length ? `ERRORS:\n${errors.join('\n')}` : `postseason OK on a computer and a phone (a real season), no browser errors; screenshots: ${shots.join(' ')}`)
if (errors.length) process.exit(1)
