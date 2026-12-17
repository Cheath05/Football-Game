// The roster's tools against the real backend (--real; there is no stand-in). Starts a Classic career
// at Ohio State in slot 3 (deleting what was there: a throwaway server's slot, target.mjs), then on a
// computer (1400×900) and on a phone (375×812, touch):
// - the roster's filters: a position, a class and "Leaving after this season" (as the API's
//   seasons_left and draft watch say), kept in the address so Back from a player keeps them;
// - compare mode: tap two players on the roster to open them side by side;
// - a prospect's Compare: the picker offers his position first; picking a player shows both, the
//   recruit's ratings hidden ("?"), and Back returns to the picker;
// - a player page's Compare;
// - the depth chart's warnings for positions thin next season (as GET /api/roster/thin has them),
//   each linking to the recruiting prospects at the position.
// On the phone nothing is wider than the screen and every tap target is at least 44 px. Saves
// screenshots.
// Usage: node e2e/rostertools.mjs [base url] [screenshot dir] --real
import os from 'node:os'
import path from 'node:path'

import { chromium, devices } from 'playwright'

import { target } from './target.mjs'

const args = process.argv.slice(2)
if (!args.includes('--real')) {
  console.log('rostertools.mjs starts a career on the server: run it with --real')
  process.exit(0)
}
const [baseArg, outArg] = args.filter((a) => !a.startsWith('--'))
const base = await target(baseArg)
const out = outArg || os.tmpdir()
const call = async (method, route, body) => {
  const response = await fetch(new URL(`/api${route}`, base), body === undefined ? { method } : { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  if (!response.ok) throw new Error(`${method} /api${route}: ${response.status} ${await response.text()}`)
  return response.json()
}
const api = (route) => call('GET', route)

const world = await api('/world')
if (!world.built) {
  console.log("the world isn't built (cfbcoach build-world): skipping the roster tools' checks")
  process.exit(0)
}
const TEAM = 'ohio-state'
await fetch(new URL('/api/saves/3', base), { method: 'DELETE' })
await call('POST', '/career/new', { slot: 3, mode: 'classic', team: TEAM, coach: 'Dale Pruitt' })
const roster = (await api(`/teams/${TEAM}`)).roster
const thin = await api('/roster/thin')

const errors = []
const check = (ok, problem) => ok || errors.push(problem)
const shots = []
const settle = (page) => page.evaluate(() => Promise.all(document.getAnimations().map((a) => a.finished))).catch(() => undefined)
const shoot = async (page, name, full = false) => {
  await settle(page)
  const file = path.join(out, `cfbcoach-rostertools-${name}.png`)
  await page.screenshot({ path: file, fullPage: full })
  shots.push(file)
}
const params = (page) => Object.fromEntries(new URL(page.url()).searchParams)

/** On a phone: the page never scrolls sideways; every tap target is at least 44 px. */
async function fits(page, where) {
  await settle(page)
  const [scroll, inner] = await page.evaluate(() => [document.scrollingElement.scrollWidth, window.innerWidth])
  check(scroll <= inner, `phone, ${where}: the page is ${scroll}px wide on a ${inner}px screen`)
  const small = await page.evaluate(() =>
    [...document.querySelectorAll('button, a[href], input, select, textarea, summary, [role="button"], [role="radio"]')]
      .filter((el) => el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden')
      .filter((el) => !el.closest('.cc-table-scroll'))
      .map((el) => [el, el.getBoundingClientRect()])
      .filter(([, box]) => box.width < 44 || box.height < 44)
      .map(([el, box]) => `"${(el.getAttribute('aria-label') || el.textContent || el.tagName).trim().slice(0, 40)}" is ${box.width.toFixed(1)}×${box.height.toFixed(1)}`),
  )
  for (const problem of small) errors.push(`phone, ${where}: ${problem}`)
}

const leaving = (p) => p.draft_watch === 'declared' || p.draft_watch === 'likely' || (p.seasons_left !== undefined && p.seasons_left <= 1)

async function filters(page, size, phone) {
  const where = (step) => `${size}, roster filters: ${step}`
  await page.goto(new URL('/roster', base).href)
  await page.locator('a.cc-roster-row').first().waitFor({ timeout: 30_000 })
  await page.getByRole('combobox', { name: 'Position' }).selectOption('WR')
  await page.waitForURL(/pos=WR/)
  const wrs = roster.filter((p) => p.position === 'WR')
  check((await page.locator('a.cc-roster-row').count()) === wrs.length, where(`${await page.locator('a.cc-roster-row').count()} rows for ${wrs.length} receivers`))
  const cls = wrs[0].class_label
  await page.getByRole('combobox', { name: 'Class' }).selectOption(cls)
  await page.waitForURL(new RegExp(`cls=${cls}`))
  const both = wrs.filter((p) => p.class_label === cls)
  check((await page.locator('a.cc-roster-row').count()) === both.length, where(`${await page.locator('a.cc-roster-row').count()} rows for ${both.length} ${cls} receivers`))
  if (phone) await fits(page, 'roster, filtered')
  await shoot(page, `${size}-roster-filtered`, !phone)
  // Back from a player keeps the filters.
  await page.locator('a.cc-roster-row').first().click()
  await page.waitForURL(/\/players\//)
  await page.goBack()
  await page.locator('a.cc-roster-row').first().waitFor()
  check(params(page).pos === 'WR' && params(page).cls === cls, where(`after Back: ${page.url()}`))
  check((await page.getByRole('combobox', { name: 'Position' }).inputValue()) === 'WR', where('the position select lost WR after Back'))
  // Leaving after this season, every position.
  await page.getByRole('button', { name: /^Clear filters/ }).click()
  await page.waitForURL((url) => !url.searchParams.has('pos'))
  await page.getByRole('button', { name: 'Leaving after this season' }).click()
  await page.waitForURL(/leaving=true/)
  const going = roster.filter(leaving)
  check((await page.locator('a.cc-roster-row').count()) === going.length, where(`${await page.locator('a.cc-roster-row').count()} leaving shown, the API's say ${going.length}`))
  await page.getByRole('button', { name: /^Clear filters/ }).click()
}

async function compareFromRoster(page, size, phone) {
  const where = (step) => `${size}, compare from the roster: ${step}`
  await page.goto(new URL('/roster?pos=QB', base).href)
  await page.locator('a.cc-roster-row').first().waitFor({ timeout: 30_000 })
  await page.getByRole('button', { name: 'Compare two' }).click()
  const rows = page.locator('a.cc-roster-row')
  await rows.nth(0).click()
  check((await rows.nth(0).getAttribute('data-picked')) !== null, where('the first tap didn’t pick him'))
  check(new URL(page.url()).pathname === '/roster', where('the first tap left the roster'))
  await rows.nth(1).click()
  await page.waitForURL(/\/compare\?/)
  const { a, b } = params(page)
  check(/^p\d+$/.test(a ?? '') && /^p\d+$/.test(b ?? ''), where(`the address: ${page.url()}`))
  await page.getByRole('table', { name: 'Side by side' }).waitFor({ timeout: 30_000 })
  const best = await page.locator('.cc-compare-val[data-best]').count()
  check(best > 0, where('no line marks the better player'))
  if (phone) await fits(page, 'compare, two players')
  await shoot(page, `${size}-compare-players`, !phone)
  await page.goBack()
  await page.waitForURL(/\/roster/)
}

async function compareFromProspect(page, size, phone) {
  const where = (step) => `${size}, compare a prospect: ${step}`
  const prospect = (await api('/recruiting/prospects?position=QB&limit=1')).rows[0]
  await page.goto(new URL(`/recruiting/${prospect.id}`, base).href)
  await page.getByRole('button', { name: `Compare ${prospect.name} with someone` }).or(page.getByRole('link', { name: `Compare ${prospect.name} with someone` })).click()
  await page.waitForURL(/\/compare\?a=r\d+/)
  const list = page.getByRole('list', { name: 'People to compare' })
  await list.waitFor({ timeout: 30_000 })
  const first = list.locator('.cc-compare-cand').first()
  check((await first.getAttribute('data-same')) !== null, where('the picker doesn’t offer his position first'))
  if (phone) await fits(page, 'compare, the picker')
  await shoot(page, `${size}-compare-picker`, !phone)
  await first.click()
  await page.waitForURL(/b=p\d+/)
  await page.getByRole('table', { name: 'Key ratings' }).waitFor()
  const cells = await page.getByRole('table', { name: 'Key ratings' }).getByRole('cell').allTextContents()
  check(cells.some((t) => t.trim() === '?'), where('the recruit’s ratings aren’t hidden'))
  const page_ = await api(`/recruiting/prospects/${prospect.id}`)
  const overall = page_.scouted.overall[0] === page_.scouted.overall[1] ? String(page_.scouted.overall[0]) : `${page_.scouted.overall[0]}-${page_.scouted.overall[1]}`
  const sideBySide = await page.getByRole('table', { name: 'Side by side' }).textContent()
  check(sideBySide.includes(overall), where(`his scouted overall ${overall} isn’t shown`))
  if (phone) await fits(page, 'compare, a prospect and a player')
  await shoot(page, `${size}-compare-prospect`, !phone)
  await page.goBack()
  await page.waitForURL((url) => url.pathname === '/compare' && !url.searchParams.has('b'))
  await list.waitFor()
}

async function compareFromPlayer(page) {
  const p = roster[0]
  await page.goto(new URL(`/players/${p.id}`, base).href)
  await page.getByRole('link', { name: `Compare ${p.first_name} ${p.last_name} with someone` }).click()
  await page.waitForURL(new RegExp(`/compare\\?a=p${p.id}`))
}

async function depth(page, size, phone) {
  const where = (step) => `${size}, depth chart: ${step}`
  await page.goto(new URL('/roster?view=depth', base).href)
  await page.locator('.cc-depth, [aria-label="Depth chart"], .cc-depth-pos').first().waitFor({ timeout: 30_000 }).catch(() => undefined)
  if (thin.positions.length === 0) {
    check((await page.locator('.cc-thin').count()) === 0, where('a warning with nothing thin'))
    return
  }
  const box = page.locator('.cc-thin')
  await box.waitFor({ timeout: 30_000 })
  for (const t of thin.positions) check((await box.locator(`[data-position="${t.position}"]`).count()) === 1, where(`no warning for ${t.position}`))
  if (phone) await fits(page, 'depth chart warnings')
  await shoot(page, `${size}-depth-thin`, false)
  const t = thin.positions[0]
  await box.getByRole('link', { name: new RegExp(`^Recruit `) }).first().click()
  await page.waitForURL(/\/recruiting\?/)
  check(params(page).position === t.position && params(page).tab === 'prospects', where(`the link went to ${page.url()}`))
}

for (const [size, options, phone] of [
  ['desktop', { viewport: { width: 1400, height: 900 } }, false],
  ['phone', { ...devices['iPhone 13'], viewport: { width: 375, height: 812 } }, true],
]) {
  const browser = await chromium.launch()
  const page = await (await browser.newContext(options)).newPage()
  page.on('pageerror', (e) => errors.push(`${size}: ${e.message}`))
  page.on('console', (m) => m.type() === 'error' && errors.push(`${size}: ${m.text()} (${m.location().url})`))
  try {
    await filters(page, size, phone)
    await compareFromRoster(page, size, phone)
    await compareFromProspect(page, size, phone)
    await compareFromPlayer(page)
    await depth(page, size, phone)
  } catch (e) {
    errors.push(`${size}: ${e instanceof Error ? e.message : String(e)}`)
    await shoot(page, `${size}-failed`, true).catch(() => undefined)
  }
  await browser.close()
}
console.log(shots.join('\n'))
console.log(errors.length ? `ERRORS:\n${errors.join('\n')}` : 'roster tools OK on a computer and a phone, no browser errors')
if (errors.length) process.exit(1)
