// The money pages (M8) against the real backend (--real; there is no stand-in). Uses the career the
// server has loaded, or starts a Classic one at FIU in slot 2. Then on a computer (1400×900) and on a
// phone (375×812, touch):
// - Finances: the budget, the NIL collective, the five facilities (on the computer, an upgrade when
//   the reserves allow); the revenue share (in the preseason: one player's share changed and saved,
//   then the automatic split again; otherwise read only); the ledger opened;
// - the transfer portal: before the window, the players at risk and a retention offer to one; with
//   the window open, the entrants filtered by position and an offer made and withdrawn; the user's
//   offers.
// Each change is checked against the API. On the phone nothing is wider than the screen and every
// tap target is at least 44 px. Saves screenshots.
// Usage: node e2e/money.mjs [base url] [screenshot dir] --real
import os from 'node:os'
import path from 'node:path'

import { chromium, devices } from 'playwright'

import { target } from './target.mjs'

const args = process.argv.slice(2)
if (!args.includes('--real')) {
  console.log('money.mjs changes a career on the server: run it with --real')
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

const world = await api('/world')
if (!world.built) {
  console.log("the world isn't built (cfbcoach build-world): skipping money")
  process.exit(0)
}
if (!(await fetch(new URL('/api/career', base))).ok) {
  await api('/career/new', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ slot: 2, mode: 'classic', team: 'fiu', coach: 'Dale Pruitt' }) })
  console.log('started a Classic career at FIU in slot 2')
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
  const file = path.join(out, `cfbcoach-money-${name}.png`)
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

async function answered(page, method, route, act) {
  const match = (r) => r.request().method() === method && new URL(r.url()).pathname.startsWith(`/api${route}`)
  const [response] = await Promise.all([page.waitForResponse(match, { timeout: 30_000 }), act()])
  check(response.ok(), `${method} /api${route} answered ${response.status()}: ${await response.text().catch(() => '')}`)
  return response
}

async function finances(page, size, phone) {
  const where = (step) => `${size}, finances: ${step}`
  await page.goto(new URL('/finances', base).href)
  await page.locator('#fin-budget').waitFor()
  const f = await api('/finances')
  const rows = page.getByRole('list', { name: 'Facilities' }).locator('.cc-staff-row')
  check((await rows.count()) === f.facilities.length && f.facilities.length === 5, where(`${await rows.count()} facilities`))
  for (const label of ['Budget', 'Reserves', 'Collective', 'Available']) check(await page.getByText(label, { exact: true }).first().isVisible(), where(`no ${label}`))
  if (!phone) {
    const can = f.facilities.find((x) => !x.upgrading_to && x.upgrade_cost !== null && x.upgrade_cost <= f.reserves)
    if (can) {
      await page.getByRole('button', { name: `Upgrade the ${can.name.toLowerCase()}` }).click()
      await answered(page, 'POST', `/finances/facilities/${can.kind}/upgrade`, () => page.getByRole('dialog').getByRole('button', { name: 'Upgrade', exact: true }).click())
      const after = (await api('/finances')).facilities.find((x) => x.kind === can.kind)
      check(after.upgrading_to === can.level + 1, where(`the ${can.name} isn't upgrading`))
      console.log(`${size}: ${can.name} upgrading to level ${after.upgrading_to}, ready ${after.ready}`)
    } else console.log(`${size}: no facility the reserves can upgrade`)
  }
  // What each facility does (the API's `helps`), and the "How this works" help, opened.
  for (const x of f.facilities) {
    const list = page.getByRole('list', { name: `What the ${x.name.toLowerCase()} does` })
    check((await list.locator('li').count()) >= x.helps.length && x.helps.length > 0, where(`the ${x.name} shows no effects`))
    check((await list.innerText()).includes(x.helps[0]), where(`the ${x.name}'s effects don't match the API`))
  }
  const helps = page.locator('details.cc-explain')
  check((await helps.count()) >= 4, where(`${await helps.count()} "How this works" folds`))
  for (const [title, words] of [
    ['How this works: budget and reserves', `${Math.round(f.rules.deficit_cover * 100)}%`],
    ['How this works: money in and out', 'Money out.'],
    ['How this works: the NIL collective', 'name, image and likeness'],
    ['How this works: facilities', 'facilities score'],
    ['How this works: the revenue share', 'Underpaid players'],
  ]) {
    const fold = page.locator('details.cc-explain', { hasText: title })
    await fold.locator('summary').click()
    check((await fold.innerText()).includes(words), where(`"${title}" doesn't say "${words}"`))
  }
  if (phone) await fits(page, 'finances help')
  if (phone) await fits(page, 'finances')
  await shoot(page, `${size}-finances`, !phone)

  const share = await api('/revenue-share')
  const list = page.getByRole('list', { name: "Players' revenue share" })
  await list.locator('.cc-staff-row').first().waitFor()
  check((await list.locator('.cc-staff-row').count()) === share.players.length, where('players missing from the revenue share'))
  if (share.editable) {
    const p = share.players.at(-1)
    const want = Math.round(p.revenue_share / 100_000) + 10
    const input = page.getByLabel(`${p.first_name} ${p.last_name}'s revenue share ($K)`)
    await input.fill(String(want))
    await answered(page, 'PUT', '/revenue-share', () => page.getByRole('button', { name: /^Save 1 change/ }).click())
    const saved = (await api('/revenue-share')).players.find((x) => x.id === p.id)
    check(saved.revenue_share === want * 100_000, where(`${p.last_name}'s share is ${saved.revenue_share}, not ${want * 100_000}`))
    await answered(page, 'POST', '/revenue-share/auto', () => page.getByRole('button', { name: 'Auto split' }).click())
    const auto = (await api('/revenue-share')).players.find((x) => x.id === p.id)
    check(auto.source === 'auto' || auto.source === null || auto.source === 'retention', where(`after Auto split ${p.last_name}'s share is ${auto.source}`))
    console.log(`${size}: ${p.last_name}'s share ${p.revenue_share / 100} → ${saved.revenue_share / 100}, then the automatic split (${auto.revenue_share / 100})`)
  } else check((await list.locator('input').count()) === 0, where('the revenue share is editable out of the preseason'))
  await page.locator('details.cc-fold > summary', { hasText: 'Ledger' }).click()
  await page.getByRole('list', { name: 'Ledger' }).waitFor()
  const entries = await page.getByRole('list', { name: 'Ledger' }).locator('li').count()
  check(entries >= 2, where(`the ledger has ${entries} lines`))
  if (phone) await fits(page, 'revenue share and ledger')
  await shoot(page, `${size}-ledger`)
}

async function portal(page, size, phone) {
  const where = (step) => `${size}, portal: ${step}`
  const risk = await api('/portal/at-risk')
  await page.goto(new URL('/portal', base).href)
  await page.getByRole('radiogroup', { name: 'Portal view' }).waitFor()
  const view = (name) => page.getByRole('radiogroup', { name: 'Portal view' }).getByRole('radio', { name })
  // The roster plan (the default view): every position, its needs as the API has them.
  const plan = await api('/portal/plan')
  const rows = page.getByRole('list', { name: 'Roster plan by position' }).locator(':scope > li')
  await rows.first().waitFor()
  check((await rows.count()) === plan.positions.length, where(`${await rows.count()} plan positions of ${plan.positions.length}`))
  const short = plan.positions.find((x) => x.need > 0) ?? plan.positions[0]
  const fold = rows.filter({ has: page.locator('.cc-plan-key', { hasText: new RegExp(`^${short.position}$`) }) })
  await fold.locator('summary').click()
  const players = await fold.getByRole('list', { name: `${short.position} next season` }).locator('li').count()
  check(players === Math.max(1, short.returning.length + short.transfers.length + short.commits.length), where(`${short.position}: ${players} players listed`))
  // The portal assistant: its advice as the API gives it, and its switch.
  const advice = await api('/portal/assistant')
  const assistant = page.getByRole('region', { name: 'Portal assistant' })
  if (advice.window === 'before') {
    check((await assistant.getByRole('list', { name: 'Keep' }).locator('.cc-staff-row').count()) === advice.keep.length, where('keep list'))
    if (advice.keep[0]) check((await assistant.innerText()).includes(advice.keep[0].reason), where('no keep reason'))
  }
  const toggle = page.getByRole('switch', { name: /Portal assistant/ })
  await answered(page, 'PUT', '/portal/assistant', () => toggle.click())
  check((await api('/portal/assistant')).auto === !advice.auto, where('the portal assistant switch did nothing'))
  for (let i = 0; i < 150 && (await toggle.getAttribute('aria-checked')) !== String(!advice.auto); i++) await page.waitForTimeout(100)
  await answered(page, 'PUT', '/portal/assistant', () => toggle.click())
  check((await api('/portal/assistant')).auto === advice.auto, where("the portal assistant didn't switch back"))
  if (phone) await fits(page, 'plan')
  await shoot(page, `${size}-plan`)
  console.log(`${size}: plan ${plan.need} places to fill (${plan.from_high_school} from high school), ${plan.from_portal} starting places for the portal, ${plan.leaving} may leave; assistant: keep ${advice.keep.length}, let go ${advice.let_go.length}`)

  await view('At risk').click()
  const atRisk = page.getByRole('list', { name: 'Players at risk' }).locator('.cc-staff-row')
  if (risk.players.length) await atRisk.first().waitFor()
  check((await atRisk.count()) === Math.min(40, risk.players.length), where(`${await atRisk.count()} at risk shown of ${risk.players.length}`))
  if (risk.window.state === 'before' && risk.players.length) {
    const p = risk.players[phone ? 1 : 0] ?? risk.players[0]
    await page.getByRole('button', { name: `Retention offer to ${p.first_name} ${p.last_name}` }).click()
    const dialog = page.getByRole('dialog')
    await dialog.getByLabel('Promised role').selectOption('rotation')
    await answered(page, 'POST', '/portal/retain', () => dialog.getByRole('button', { name: 'Make retention offer' }).click())
    const offers = (await api('/portal/offers')).offers
    check(offers.some((o) => o.player_id === p.id && o.kind === 'retention'), where(`no retention offer to ${p.last_name}`))
    console.log(`${size}: retention offer to ${p.first_name} ${p.last_name} (${Math.round(p.chance * 100)}% to leave)`)
  }
  if (phone) await fits(page, 'at risk')
  await shoot(page, `${size}-at-risk`)

  await view('Entrants').click()
  await page.locator('#portal-entrants').waitFor()
  const all = await api('/portal')
  if (all.entrants.length) {
    const position = all.entrants[0].position
    await answered(page, 'GET', '/portal', () => page.getByLabel('Position', { exact: true }).selectOption(position))
    const subs = await page.getByRole('list', { name: 'Entrants' }).locator('.cc-staff-who > .cc-staff-sub:nth-of-type(1)').allTextContents()
    check(subs.length > 0 && subs.every((s) => s.startsWith(`${position} `)), where(`filtering by ${position} shows ${subs[0]}`))
    const e = (await api(`/portal?position=${position}`)).entrants.find((x) => x.status === 'open')
    if (e) {
      await page.getByRole('button', { name: new RegExp(`(Offer|Change your offer to) ${e.first_name} ${e.last_name}$`) }).click()
      await answered(page, 'POST', '/portal/offers', () => page.getByRole('dialog').getByRole('button', { name: 'Send offer' }).click())
      check((await api('/portal/offers')).offers.some((o) => o.player_id === e.id && o.kind === 'transfer'), where(`no offer to ${e.last_name}`))
      await answered(page, 'DELETE', '/portal/offers', () => page.getByRole('button', { name: `Withdraw your offer to ${e.first_name} ${e.last_name}` }).first().click())
      check(!(await api('/portal/offers')).offers.some((o) => o.player_id === e.id && o.status === 'open'), where(`the offer to ${e.last_name} is still open`))
      console.log(`${size}: offered ${e.first_name} ${e.last_name} (${e.position}) and withdrew it`)
    }
  } else {
    const empty = page.locator('section[aria-labelledby="portal-entrants"]').getByText(/Nobody yet|No entrants/)
    check(await empty.waitFor({ timeout: 10000 }).then(() => true, () => false), where('no word that the portal is empty'))
  }
  if (phone) await fits(page, 'entrants')
  await shoot(page, `${size}-entrants`)

  await view('Your offers').click()
  await page.locator('#portal-offers').waitFor()
  const mine = (await api('/portal/offers')).offers.length
  check((await page.getByRole('list', { name: 'Your offers' }).locator('.cc-staff-row').count()) === mine, where('offers missing'))
  if (phone) await fits(page, 'your offers')
  console.log(`${size}: the window is ${risk.window.state}; ${all.entrants.length} entrants; ${mine} offers of yours`)
}

/** Last (a screenshot taller than the screen drops the phone's touch emulation): the facilities
 * with their help open, and the budget and revenue-share help. */
async function helpShot(page, size) {
  // The roster plan with a short position opened, and the portal assistant.
  await page.goto(new URL('/portal?view=plan', base).href)
  const plan = page.getByRole('list', { name: 'Roster plan by position' })
  await plan.locator(':scope > li').first().waitFor()
  const short = plan.locator('.cc-plan-pos[data-short]').first()
  if (await short.count()) await short.locator('summary').click()
  await settle(page)
  for (const [name, target] of [
    ['portal-plan', plan.locator('xpath=ancestor::section[1]')],
    ['portal-assistant', page.getByRole('region', { name: 'Portal assistant' })],
  ]) {
    const file = path.join(out, `cfbcoach-money-${size}-${name}.png`)
    await target.screenshot({ path: file, style: '.mantine-AppShell-header, .mantine-AppShell-footer { visibility: hidden; }' })
    shots.push(file)
  }
  await page.goto(new URL('/finances', base).href)
  await page.locator('#fin-budget').waitFor()
  for (const [id, title, name] of [
    ['#fin-facilities', 'How this works: facilities', 'facilities-help'],
    ['#fin-budget', 'How this works: budget and reserves', 'budget-help'],
    ['#fin-share', 'How this works: the revenue share', 'share-help'],
  ]) {
    const section = page.locator(id).locator('xpath=ancestor::section[1]')
    await section.locator('details.cc-explain', { hasText: title }).locator('summary').click()
    await settle(page)
    const file = path.join(out, `cfbcoach-money-${size}-${name}.png`)
    await section.screenshot({ path: file, style: '.mantine-AppShell-header, .mantine-AppShell-footer { visibility: hidden; }' })
    shots.push(file)
  }
}

const runs = [
  ['desktop', { viewport: { width: 1400, height: 900 } }, false],
  ['phone', { ...devices['iPhone 13'], viewport: { width: 375, height: 812 } }, true],
]
for (const [size, options, phone] of runs) {
  const { browser, page } = await open(size, options)
  try {
    for (const step of [finances, portal, helpShot]) {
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

console.log(errors.length ? `ERRORS:\n${errors.join('\n')}` : `money OK on a computer and a phone (the real backend), no browser errors; screenshots: ${shots.join(' ')}`)
if (errors.length) process.exit(1)
