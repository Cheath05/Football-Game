// The recruiting pages (M7) against the real backend (--real; there is no stand-in). Uses the career
// the server has loaded, or starts a Classic one at FIU in slot 2. Then on a computer (1400×900) and
// on a phone (375×812, touch):
// - Recruiting: the week's figures; the assistant switched on and off again;
// - Prospects: filtered by position and stars (every row matches), and one added to the board;
// - the board: his interest bar, a call more this week, an offer, scouting and a visit (while the
//   cycle is open);
// - his page: the scouted ranges, all ten factors with what matters to him, the top schools;
// - the class and the team class rankings.
// Each change is checked against the API. On the phone nothing is wider than the screen and every
// tap target is at least 44 px. Saves screenshots.
// Usage: node e2e/recruiting.mjs [base url] [screenshot dir] --real
import os from 'node:os'
import path from 'node:path'

import { chromium, devices } from 'playwright'

import { target } from './target.mjs'

const args = process.argv.slice(2)
if (!args.includes('--real')) {
  console.log('recruiting.mjs changes a career on the server: run it with --real')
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
const send = (method, route, body) => api(route, { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })

const world = await api('/world')
if (!world.built) {
  console.log("the world isn't built (cfbcoach build-world): skipping recruiting")
  process.exit(0)
}
if (!(await fetch(new URL('/api/career', base))).ok) {
  await send('POST', '/career/new', { slot: 2, mode: 'classic', team: 'fiu', coach: 'Dale Pruitt' })
  console.log('started a Classic career at FIU in slot 2')
}

const errors = []
const check = (ok, problem) => ok || errors.push(problem)
const shots = []

async function open(size, options) {
  const browser = await chromium.launch()
  const page = await (await browser.newContext(options)).newPage()
  page.on('pageerror', (e) => errors.push(`${size}: ${e.message}`))
  // A 409 for /api/career (no career yet) and a 422 for a refused move are answers, not faults.
  const expected = (m) => (m.text().includes('409') && m.location().url.endsWith('/api/career')) || m.text().includes('422')
  page.on('console', (m) => m.type() === 'error' && !expected(m) && errors.push(`${size}: ${m.text()} (${m.location().url})`))
  return { browser, page }
}

const settle = (page) => page.evaluate(() => Promise.all(document.getAnimations().map((a) => a.finished))).catch(() => undefined)
const shoot = async (page, name, full = false) => {
  await settle(page)
  const file = path.join(out, `cfbcoach-recruiting-${name}.png`)
  await page.screenshot({ path: file, fullPage: full })
  shots.push(file)
}

/** On a phone: the page never scrolls sideways; every tap target is at least 44 px. */
async function fits(page, where) {
  await settle(page)
  const [scroll, inner] = await page.evaluate(() => [document.scrollingElement.scrollWidth, window.innerWidth])
  check(scroll <= inner, `phone, ${where}: the page is ${scroll}px wide on a ${inner}px screen`)
  const small = await page.evaluate(() =>
    [...document.querySelectorAll('button, a[href], input, select, textarea, summary, [role="button"], [role="radio"], [role="switch"]')]
      .filter((el) => el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden')
      .map((el) => [el, el.getBoundingClientRect()])
      .filter(([, box]) => box.width < 44 || box.height < 44)
      .map(([el, box]) => `"${(el.getAttribute('aria-label') || el.textContent || el.tagName).trim().slice(0, 40)}" is ${box.width.toFixed(1)}×${box.height.toFixed(1)}`),
  )
  for (const problem of small) errors.push(`phone, ${where}: ${problem}`)
}

/** Wait for the page's request to an API route to be answered, while ``act`` runs. */
async function answered(page, method, route, act) {
  const match = (r) => r.request().method() === method && new URL(r.url()).pathname.startsWith(`/api${route}`)
  const [response] = await Promise.all([page.waitForResponse(match, { timeout: 30_000 }), act()])
  check(response.ok(), `${method} /api${route} answered ${response.status()}: ${await response.text().catch(() => '')}`)
  return response
}

const tab = (page, name) => page.getByRole('radiogroup', { name: 'Recruiting view' }).getByRole('radio', { name })
const shared = { picked: [] } // the prospects each run put on the board

async function overview(page, size, phone) {
  const where = (step) => `${size}, recruiting: ${step}`
  await page.goto(new URL('/recruiting', base).href)
  const week = page.getByRole('region', { name: 'This week' })
  await week.waitFor()
  const labels = (await week.locator('.cc-label').allTextContents()).map((t) => t.trim())
  for (const l of ['Hours', 'Offers', 'Board', 'Scouting', 'Commits', 'Class rank']) check(labels.includes(l), where(`no ${l} figure`))
  const before = (await api('/recruiting')).auto
  const toggle = page.getByRole('switch', { name: /Recruiting assistant/ })
  const shows = async (on) => {
    for (let i = 0; i < 150 && (await toggle.getAttribute('aria-checked')) !== String(on); i++) await page.waitForTimeout(100)
  }
  await shows(before)
  await answered(page, 'PUT', '/recruiting/assistant', () => toggle.click())
  check((await api('/recruiting')).auto === !before, where('the assistant switch did nothing'))
  await shows(!before) // the page has the new state before the second tap
  await answered(page, 'PUT', '/recruiting/assistant', () => toggle.click())
  check((await api('/recruiting')).auto === before, where("the assistant didn't switch back"))
  // The needs come from the roster plan: its link, and the portal's places as the API has them.
  check(await week.getByRole('link', { name: 'roster plan' }).isVisible(), where('no link to the roster plan'))
  const portalNeeds = Object.entries((await api('/recruiting')).portal_needs)
  if (portalNeeds.length) check((await week.innerText()).includes(`Starters to find in the portal: ${portalNeeds.map(([p, n]) => `${p} ${n}`).join(' · ')}`), where('portal needs missing'))
  // The contacts help, opened: the week's hours and the contacts table with the game's numbers.
  const help = week.locator('details.cc-explain')
  await help.locator('summary').click()
  const r = await api('/recruiting')
  const text = await help.innerText()
  check(text.includes(`${r.hours.budget} hours a week`), where(`the help doesn't give the ${r.hours.budget} hours`))
  const cells = await help.getByRole('table', { name: 'Contacts' }).locator('tbody tr').allInnerTexts()
  check(cells.length === 3 && cells[0].includes(String(r.rules.call_points)) && cells[2].startsWith('In-home visit'), where(`contacts table: ${cells.join(' | ')}`))
  for (const words of ['Official visit', 'Commitment.', 'A good weekly routine']) check(text.toLowerCase().includes(words.toLowerCase()), where(`the help has no "${words}"`))
  if (phone) await fits(page, 'recruiting help')
  await help.locator('summary').click()
  if (phone) await fits(page, 'recruiting')
  await shoot(page, `${size}-overview`)
  console.log(`${size}: assistant switched on and off; ${(await week.locator('.cc-budget-value').allTextContents()).join(' · ')}`)
}

async function prospects(page, size, phone) {
  const where = (step) => `${size}, prospects: ${step}`
  await page.goto(new URL('/recruiting?tab=prospects', base).href)
  const list = page.getByRole('list', { name: 'Prospects' })
  await list.locator('.cc-staff-row').first().waitFor()
  const position = phone ? 'WR' : 'QB'
  await answered(page, 'GET', '/recruiting/prospects', () => page.getByLabel('Position', { exact: true }).selectOption(position))
  await answered(page, 'GET', '/recruiting/prospects', () => page.getByLabel('Stars', { exact: true }).selectOption(phone ? '3' : '4'))
  await page.waitForFunction((pos) => [...document.querySelectorAll('[aria-label="Prospects"] .cc-staff-sub:first-of-type')].every((el) => el.textContent.includes(` ${pos} `)), position, { timeout: 10_000 }).catch(() => undefined)
  const subs = await list.locator('.cc-staff-row .cc-staff-who > .cc-staff-sub:nth-of-type(1)').allTextContents()
  check(subs.length > 0, where(`no ${position} prospects`))
  check(subs.every((s) => s.includes(` ${position} `)), where(`a row that isn't a ${position}: ${subs.find((s) => !s.includes(` ${position} `))}`))
  const add = list.locator('.cc-staff-row button:not([disabled])', { hasText: 'Add' }).first()
  const r = await api('/recruiting')
  if (r.period !== 'closed' && (await add.count())) {
    const who = (await add.getAttribute('aria-label')).replace(/^Add /, '').replace(/ to the board$/, '')
    await answered(page, 'POST', '/recruiting/board', () => add.click())
    const board = await api('/recruiting/board')
    const row = board.rows.find((x) => x.prospect.name === who)
    check(!!row, where(`${who} isn't on the board`))
    if (row) shared.picked.push(row.prospect.id)
    console.log(`${size}: ${subs.length} ${position}s shown; added ${who} to the board`)
  } else console.log(`${size}: ${subs.length} ${position}s shown; the cycle is ${r.period}, nobody added`)
  if (phone) await fits(page, 'prospects')
  await shoot(page, `${size}-prospects`)
}

async function board(page, size, phone) {
  const where = (step) => `${size}, board: ${step}`
  await page.goto(new URL('/recruiting', base).href)
  const id = shared.picked.at(-1)
  if (!id) {
    console.log(`${size}: nobody to work on the board`)
    return
  }
  const rows = page.getByRole('list', { name: 'Your board' }).locator('.cc-rec-row')
  await rows.first().waitFor()
  const name = (await api(`/recruiting/prospects/${id}`)).name
  const row = rows.filter({ has: page.getByRole('link', { name, exact: true }) })
  check((await row.locator('.cc-rec-interest[role="img"]').count()) >= 1, where('no interest bar'))
  const calls = (await api('/recruiting/board')).rows.find((x) => x.prospect.id === id).plan.calls
  await answered(page, 'POST', '/recruiting/plan', () => row.getByRole('button', { name: 'More calls' }).click())
  const planned = (await api('/recruiting/board')).rows.find((x) => x.prospect.id === id).plan.calls
  check(planned === calls + 1, where(`calls ${calls} → ${planned}`))
  const r = await api('/recruiting')
  if (r.offers.open < r.offers.max) {
    await answered(page, 'POST', '/recruiting/offers', () => row.getByRole('button', { name: `Offer ${name}` }).click())
    check((await api(`/recruiting/prospects/${id}`)).offered, where(`${name} has no offer`))
  }
  if (r.scouting.left >= r.scouting.cost) {
    await answered(page, 'POST', '/recruiting/scout', () => row.getByRole('button', { name: `Scout ${name}` }).click())
    check((await api(`/recruiting/prospects/${id}`)).scouted.knowledge > 0, where(`scouting ${name} learned nothing`))
  }
  await row.getByRole('button', { name: `Host ${name}` }).click()
  const dialog = page.getByRole('dialog')
  await answered(page, 'POST', '/recruiting/visits', () => dialog.getByRole('button', { name: phone || !r.home_games.length ? 'Unofficial visit' : 'Official visit', exact: true }).click())
  const visits = (await api(`/recruiting/prospects/${id}`)).visits
  check(visits.some((v) => v.status === 'scheduled'), where(`${name} has no visit scheduled`))
  // Contact top targets: one tap replaces the week's plan, within the hours.
  if (!r.auto && r.period !== 'closed') {
    await answered(page, 'POST', '/recruiting/plan/top', () => page.getByRole('button', { name: 'Contact top targets' }).click())
    const after = await api('/recruiting')
    check(after.hours.planned > 0 && after.hours.planned <= after.hours.budget + 1e-6, where(`contact top targets planned ${after.hours.planned} of ${after.hours.budget} hours`))
    console.log(`${size}: contact top targets: ${after.hours.planned} of ${after.hours.budget} hours planned`)
  }
  if (phone) await fits(page, 'board')
  await shoot(page, `${size}-board`, !phone)
  console.log(`${size}: ${name}: calls ${calls} → ${planned}, offered, scouted, ${visits.at(-1)?.kind} visit ${visits.at(-1)?.date}`)
}

async function prospect(page, size, phone) {
  const where = (step) => `${size}, prospect: ${step}`
  const id = shared.picked.at(-1) ?? (await api('/recruiting/prospects?limit=1')).rows[0].id
  await page.goto(new URL('/recruiting', base).href)
  await page.getByRole('region', { name: 'This week' }).waitFor()
  const p = await api(`/recruiting/prospects/${id}`)
  if (shared.picked.length) {
    await page.getByRole('list', { name: 'Your board' }).getByRole('link', { name: p.name, exact: true }).first().click()
  } else await page.goto(new URL(`/recruiting/${id}`, base).href)
  await page.getByRole('heading', { name: p.name }).waitFor()
  check(page.url().endsWith(`/recruiting/${id}`), where(`opened ${page.url()}`))
  const factors = page.getByRole('list', { name: 'Factors' }).locator('li')
  check((await factors.count()) === 10, where(`${await factors.count()} factors`))
  check((await factors.locator('xpath=self::li[@data-key]').count()) === p.matters.length, where("what matters to him isn't marked"))
  for (const label of ['Overall', 'Potential', 'Development']) check(await page.getByText(label, { exact: true }).isVisible(), where(`no ${label}`))
  check(await page.getByRole('heading', { name: 'Top schools' }).isVisible(), where('no top schools'))
  if (phone) await fits(page, 'prospect')
  await shoot(page, `${size}-prospect`, !phone)
  console.log(`${size}: ${p.name}'s page: ${p.matters.join(', ')} matter; ${p.top_schools.length} top schools`)
}

async function classes(page, size, phone) {
  const where = (step) => `${size}, class: ${step}`
  await page.goto(new URL('/recruiting', base).href)
  await tab(page, 'Class').click()
  await page.locator('#rec-class').waitFor()
  const mine = await api('/recruiting/class')
  const shown = await page.getByRole('list', { name: 'Your class' }).locator('.cc-staff-row').count()
  check(shown === mine.recruits.length, where(`${shown} recruits shown of ${mine.recruits.length}`))
  if (phone) await fits(page, 'class')
  await tab(page, 'Rankings').click()
  await page.locator('#rec-rankings').waitFor()
  const ranked = (await api('/recruiting/rankings')).rows.length
  const rows = await page.locator('.cc-rec-table tbody tr').count()
  check(rows === Math.min(50, ranked), where(`${rows} ranked classes shown of ${ranked}`))
  if (phone) await fits(page, 'rankings')
  await shoot(page, `${size}-rankings`)
  console.log(`${size}: your class ${mine.recruits.length} (#${mine.rank ?? '–'}); ${ranked} classes ranked`)
}

/** Last (a screenshot taller than the screen drops the phone's touch emulation): the contacts help. */
async function helpShot(page, size) {
  await page.goto(new URL('/recruiting', base).href)
  const week = page.getByRole('region', { name: 'This week' })
  await week.waitFor()
  await week.locator('details.cc-explain summary').click()
  await settle(page)
  const file = path.join(out, `cfbcoach-recruiting-${size}-contacts-help.png`)
  await week.screenshot({ path: file, style: '.mantine-AppShell-header, .mantine-AppShell-footer { visibility: hidden; }' })
  shots.push(file)
}

const runs = [
  ['desktop', { viewport: { width: 1400, height: 900 } }, false],
  ['phone', { ...devices['iPhone 13'], viewport: { width: 375, height: 812 } }, true],
]
for (const [size, options, phone] of runs) {
  const { browser, page } = await open(size, options)
  try {
    for (const step of [overview, prospects, board, prospect, classes, helpShot]) {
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

console.log(errors.length ? `ERRORS:\n${errors.join('\n')}` : `recruiting OK on a computer and a phone (the real backend), no browser errors; screenshots: ${shots.join(' ')}`)
if (errors.length) process.exit(1)
