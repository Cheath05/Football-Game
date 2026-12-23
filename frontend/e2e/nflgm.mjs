// The user as an NFL team's general manager (docs/NFL.md, N4b) against the real backend, on a computer
// (1400×900) and a phone (440×900, touch), as the Cleveland Browns:
// - in July: the front office (cap, needs, contracts, the assistant), a player's sheet and a
//   restructure, free agents and a signing, a trade built from "What would you want?", the draft room
//   before its board opens;
// - with the NFL season loop (N4a): the final cutdown and the waiver wire, re-signing after the Super
//   Bowl, bids in a wave and how they went, the draft (a pick made, the next one simmed to, the
//   assistant finishing), the undrafted list.
// On the phone nothing is wider than the screen and every tap target is at least 44 px.
// A server without the NFL loop runs the July half: the career is then made an NFL team's by the test
// hook. Needs a throwaway server (temporary saves; it refuses :8400): run one on :8472 with
//   CFBCOACH_TEST_HOOKS=1 CFBCOACH_SAVES_DIR=$(mktemp -d) uvicorn cfbcoach.api.app:app --port 8472
// Usage: node e2e/nflgm.mjs [base url] [screenshot dir]
import os from 'node:os'
import path from 'node:path'

import { chromium, devices } from 'playwright'

import { freeSlot, target } from './target.mjs'

const [baseArg, outArg] = process.argv.slice(2).filter((a) => !a.startsWith('--'))
const base = await target(baseArg || 'http://127.0.0.1:8472')
const out = outArg || os.tmpdir()
const raw = (route, init) => fetch(new URL(`/api${route}`, base), init)
const api = async (route, init) => {
  const response = await raw(route, init)
  if (!response.ok) throw new Error(`${init?.method ?? 'GET'} /api${route}: ${response.status} ${await response.text()}`)
  return response.json()
}
const body = (method, data) => ({ method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) })
const post = (route, data) => api(route, body('POST', data))
const put = (route, data) => api(route, body('PUT', data))

const world = await api('/world')
if (!world.built || !world.teams_nfl) {
  console.log('the world has no NFL (cfbcoach build-world): skipping')
  process.exit(0)
}
const TEAM = 'cleveland-browns'
const slot = await freeSlot(base)
const started = await raw('/career/new', body('POST', { slot, mode: 'classic', league: 'nfl', team: TEAM, coach: 'Riley Shaw' }))
const loop = started.ok && (await started.json()).meta.career?.league === 'nfl'
const quick = () => put('/settings/quick-results', { on: true, followed: [] })
if (loop) await quick()
else {
  await post('/career/new', { slot, mode: 'classic', team: 'ohio-state', coach: 'Riley Shaw' })
  await quick() // before the hook: without the loop this route knows college careers only
  await post('/nfl/gm/test', { team: TEAM })
}

const errors = []
const check = (ok, problem) => ok || errors.push(problem)
const shots = []
let stage = 'starting'

async function open(size, options) {
  const browser = await chromium.launch()
  const page = await (await browser.newContext(options)).newPage()
  page.on('pageerror', (e) => errors.push(`${size}: ${e.message}`))
  page.on('console', (m) => {
    // without the loop the header's own calls know college careers only
    if (!loop && /\/api\/(coach|calendar)$/.test(m.location().url)) return
    if (m.type() === 'error') errors.push(`${size}: ${m.text()} (${m.location().url})`)
  })
  return { browser, page }
}

const settle = (page) => page.evaluate(() => Promise.all(document.getAnimations().map((a) => a.finished))).catch(() => undefined)

async function shoot(page, name, full = false) {
  const file = path.join(out, `nflgm-${name}.png`)
  await settle(page)
  await page.screenshot({ path: file, fullPage: full })
  shots.push(file)
}

/** On a phone: the page never scrolls sideways; every tap target is at least 44 px. */
async function fits(page, where) {
  await settle(page)
  const [scroll, inner] = await page.evaluate(() => [document.scrollingElement.scrollWidth, window.innerWidth])
  check(scroll <= inner, `phone, ${where}: the page is ${scroll}px wide on a ${inner}px screen`)
  const small = await page.evaluate(() =>
    [...document.querySelectorAll(['main', '[role="dialog"]'].flatMap((r) => ['button', 'a[href]', 'input', 'select', 'summary', '[role="button"]', '[role="radio"]'].map((s) => `${r} ${s}`)).join(', '))]
      .filter((el) => el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden')
      .map((el) => [el, el.getBoundingClientRect()])
      .filter(([, box]) => box.width < 44 || box.height < 44)
      .map(([el, box]) => `"${(el.getAttribute('aria-label') || el.textContent || el.tagName).trim().slice(0, 40)}" is ${box.width.toFixed(1)}×${box.height.toFixed(1)}`),
  )
  for (const problem of new Set(small)) errors.push(`phone, ${where}: ${problem}`)
}

const go = async (page, route) => {
  await page.goto(new URL(route, base).href)
  await page.locator('main h2').first().waitFor()
}
const said = (page) => page.locator('main [role="status"]').filter({ hasText: /\S/ }).first()
const at = (page, phone) => async (where) => {
  if (phone) await fits(page, where)
}

async function july(page, size, phone) {
  const fit = at(page, phone)
  stage = 'the front office'
  await go(page, '/nfl/office')
  await page.getByRole('heading', { name: 'Needs', exact: true }).waitFor()
  await fit('the front office')
  await shoot(page, `${size}-office`, true)

  stage = 'contracts'
  await page.getByRole('radio', { name: 'Contracts' }).click()
  await page.waitForURL((url) => url.searchParams.get('tab') === 'contracts')
  const office = await api('/nfl/gm/office')
  check((await page.locator('.cc-gm-row').count()) === office.players.length, `${size}: not every contract is listed`)
  await fit('the contracts')
  await shoot(page, `${size}-contracts`)
  await page.getByLabel('Sort by').selectOption('overall')
  await page.getByRole('radio', { name: /^Expiring/ }).click()
  await page.waitForURL((url) => url.searchParams.get('show') === 'expiring')

  stage = 'a player’s sheet'
  await page.locator('.cc-gm-row').filter({ has: page.getByText('Expiring', { exact: true }) }).first().click()
  const sheet = page.getByRole('dialog')
  await sheet.getByText('The market would pay him').waitFor()
  await sheet.getByRole('list', { name: 'Cap hits' }).waitFor()
  await fit('a player’s sheet')
  await shoot(page, `${size}-sheet`)
  await page.keyboard.press('Escape')
  await sheet.waitFor({ state: 'hidden' })

  stage = 'a restructure'
  let done = false
  for (const p of office.players.slice(0, 14)) {
    const move = (await api(`/nfl/gm/players/${p.player.id}`)).actions.find((a) => a.kind === 'restructure')
    if (!move?.ok) continue
    await go(page, '/nfl/office?tab=contracts')
    await page.locator('.cc-gm-row').filter({ hasText: p.player.name }).first().click()
    await sheet.getByRole('button', { name: 'Restructure' }).click()
    await fit('a move to confirm')
    await shoot(page, `${size}-confirm`)
    await sheet.getByRole('button', { name: /^Confirm/ }).click()
    await said(page).waitFor()
    check(/Restructured/.test(await said(page).textContent()), `${size}: the page doesn't say what the restructure did`)
    done = true
    break
  }
  check(done, `${size}: nobody could be restructured`)

  stage = 'the assistant'
  await page.getByRole('radio', { name: 'Assistant' }).click()
  await page.getByRole('heading', { name: 'Your assistant GM' }).waitFor()
  await fit('the assistant')
  await shoot(page, `${size}-assistant`)

  stage = 'free agents'
  await go(page, '/nfl/market')
  await page.locator('.cc-gm-row').first().waitFor()
  await fit('free agents')
  await shoot(page, `${size}-market`)
  await page.locator('.cc-gm-row').first().click()
  await sheet.getByRole('list', { name: 'Cap hits' }).waitFor()
  await sheet.getByLabel('A year ($M)').fill('0.1')
  await sheet.locator('.cc-gm-answer[data-level="no"]').waitFor()
  check(await sheet.getByRole('button', { name: 'Sign him' }).isDisabled(), `${size}: a player can be signed for $100,000`)
  await fit('an offer refused')
  await shoot(page, `${size}-refused`)
  await page.keyboard.press('Escape')

  stage = 'a trade'
  const other = phone ? 'chicago-bears' : 'dallas-cowboys'
  await go(page, '/nfl/trades')
  await fit('trades')
  await page.getByLabel('Trade with').selectOption(other)
  await page.getByRole('button', { name: /^Add: You get/ }).click()
  await sheet.locator('.cc-gm-row').nth(7).click()
  await fit('choosing players')
  await shoot(page, `${size}-choose`)
  await sheet.getByRole('button', { name: 'Done' }).click()
  await sheet.waitFor({ state: 'hidden' })
  await page.getByRole('button', { name: 'What would you want?' }).click()
  const wants = page.getByRole('region', { name: 'What they would want' })
  await wants.waitFor()
  await fit('what they want')
  await shoot(page, `${size}-trade-ask`, true)
  const take = wants.getByRole('button', { name: /^Offer/ })
  if (await take.count()) {
    await take.first().click()
    await page.locator('.cc-gm-answer[data-level="yes"]').waitFor()
    await fit('a trade they take')
    await shoot(page, `${size}-trade`, true)
    await page.getByRole('button', { name: 'Make the trade' }).click()
    await said(page).waitFor()
    check(/Traded/.test(await said(page).textContent()), `${size}: the page doesn't say what the trade was`)
  } else errors.push(`${size}: the ${other} would take nothing for their eighth-best player`)
  await go(page, '/nfl/trades?view=offers')
  await fit('offers to you')

  stage = 'the draft room in July'
  await go(page, '/nfl/draft-room')
  await page.getByText(/The board opens in March/).waitFor()
  await fit('the draft room in July')
  console.log(`${size}: July: ok`)
}

/** Continue until the career stops for a decision (its label is the last headline), or to a day. */
async function until(label, to = 'week') {
  const began = Date.now()
  for (let i = 0; i < 60; i++) {
    const { headlines, date } = await post('/career/advance', { to })
    if (headlines.some((h) => label.test(h))) {
      console.log(`${label} on ${date}, after ${((Date.now() - began) / 1000).toFixed(1)} s`)
      return
    }
  }
  throw new Error(`the career never stopped for ${label}`)
}

async function cutdown(page, size, phone) {
  const fit = at(page, phone)
  stage = 'the cutdown'
  await go(page, '/nfl/office')
  await page.getByText(/Final cutdown/).first().waitFor()
  await fit('the cutdown')
  await shoot(page, `${size}-cutdown`)
  if (phone) {
    await page.getByRole('button', { name: /^Assistant: Final cutdown/ }).click()
    await said(page).waitFor()
    check((await api('/nfl/gm/office')).roster.active <= 53, 'the assistant left more than 53')
    await fit('after the cutdown')
    await shoot(page, `${size}-cut`)
  }
}

async function wire(page, size, phone) {
  const fit = at(page, phone)
  stage = 'the waiver wire'
  await go(page, '/nfl/market?view=waivers')
  await page.getByRole('list', { name: 'On waivers' }).locator('.cc-gm-row').nth(phone ? 1 : 0).click()
  const sheet = page.getByRole('dialog')
  const drop = sheet.locator('select')
  await drop.waitFor()
  await drop.selectOption({ index: phone ? 2 : 1 })
  await fit('a waiver claim')
  await shoot(page, `${size}-claim`)
  await sheet.getByRole('button', { name: 'Put in a claim' }).click()
  await said(page).waitFor()
  await fit('the waiver wire')
  await shoot(page, `${size}-waivers`)
  await page.getByRole('radio', { name: 'Practice squad' }).click()
  await page.waitForURL((url) => url.searchParams.get('view') === 'practice')
  await page.getByRole('button', { name: /^List: / }).first().click()
  await page.getByRole('heading', { name: /^Your list/ }).waitFor()
  await fit('the practice squad list')
  await shoot(page, `${size}-practice`)
}

async function resign(page, size, phone) {
  const fit = at(page, phone)
  stage = 're-signing'
  await go(page, '/nfl/office')
  await page.locator('.cc-gm-todo a').filter({ hasText: /Re-sign|franchise tag/ }).first().click()
  await page.waitForURL((url) => url.searchParams.get('show') === 'expiring')
  await fit('expiring contracts')
  await shoot(page, `${size}-expiring`)
  const office = await api('/nfl/gm/office')
  for (const p of office.players.filter((r) => r.expiring).sort((a, b) => b.overall - a.overall).slice(phone ? 1 : 0, 12)) {
    const { deal } = await api(`/nfl/gm/players/${p.player.id}`)
    if (!deal || !(await post(`/nfl/gm/players/${p.player.id}/quote`, deal.terms)).ok) continue
    await page.locator('.cc-gm-row').filter({ hasText: p.player.name }).first().click()
    const sheet = page.getByRole('dialog')
    await sheet.locator('.cc-gm-answer[data-level="yes"]').waitFor()
    await fit('a new deal')
    await shoot(page, `${size}-resign`)
    await sheet.getByRole('button', { name: 'Re-sign him' }).click()
    await said(page).waitFor()
    check(/Re-signed/.test(await said(page).textContent()), `${size}: the page doesn't say he re-signed`)
    return
  }
  errors.push(`${size}: nobody would re-sign for what he wants`)
}

async function bids(page, size, phone) {
  const fit = at(page, phone)
  stage = 'free agency'
  await go(page, '/nfl/market')
  await page.locator('.cc-gm-row').first().waitFor()
  await fit('free agency')
  await shoot(page, `${size}-wave`)
  const market = await api('/nfl/gm/market')
  let n = 0
  for (const p of market.players.filter((x) => x.how === 'bid' && !x.bid).slice(phone ? 3 : 0)) {
    if (n === 2) break
    const { deal } = await api(`/nfl/gm/players/${p.player.id}`)
    if (!deal || !(await post(`/nfl/gm/players/${p.player.id}/quote`, deal.terms)).ok) continue
    await page.locator('.cc-honours-list[aria-label="Free agents"] .cc-gm-row').filter({ hasText: p.player.name }).first().click()
    const sheet = page.getByRole('dialog')
    await sheet.getByRole('list', { name: 'Cap hits' }).waitFor()
    if (n === 0) {
      await fit('a bid')
      await shoot(page, `${size}-bid`)
    }
    await sheet.getByRole('button', { name: 'Put in the bid' }).click()
    await sheet.waitFor({ state: 'hidden' })
    n++
  }
  check(n > 0, `${size}: no bid could be put in`)
  await page.getByRole('heading', { name: 'Your bids' }).waitFor()
  await fit('bids')
  await shoot(page, `${size}-bids`)
}

async function results(page, size, phone) {
  stage = 'how the bids went'
  await go(page, '/nfl/market')
  await page.getByRole('heading', { name: 'How your bids went' }).waitFor()
  await at(page, phone)('how the bids went')
  await shoot(page, `${size}-results`)
}

async function draft(page, size, phone) {
  const fit = at(page, phone)
  stage = 'the draft'
  await go(page, '/nfl/draft-room')
  const clock = page.getByRole('region', { name: 'On the clock' })
  await clock.waitFor()
  await fit('the draft room')
  await shoot(page, `${size}-draft`)
  if (!phone) return
  const mine = clock.getByRole('button', { name: 'Sim to my next pick' })
  if (await mine.count()) {
    await mine.click()
    await said(page).waitFor()
  }
  const room = await api('/nfl/gm/draft')
  if (room.clock?.yours && room.status === 'live') {
    await fit('on the clock')
    await shoot(page, `${size}-clock`, false)
    await page.getByRole('list', { name: 'Board' }).locator('.cc-gm-row').nth(1).click()
    const sheet = page.getByRole('dialog')
    const take = sheet.getByRole('button', { name: /^Draft / })
    await take.waitFor()
    await fit('a prospect')
    await shoot(page, `${size}-prospect`)
    await take.click()
    await sheet.waitFor({ state: 'hidden' })
    check((await api('/nfl/gm/draft')).mine.some((k) => k.player?.id === room.board[1].player.id), 'the pick isn’t his')
  }
  await page.getByRole('radio', { name: 'Picks' }).click()
  await fit('the picks')
  await shoot(page, `${size}-picks`)
  await page.getByRole('radio', { name: 'Needs' }).click()
  await fit('needs')
  const finish = page.getByRole('button', { name: 'Let my assistant finish today' })
  if (await finish.count()) {
    await finish.click()
    await said(page).waitFor()
  }
}

async function undrafted(page, size, phone) {
  const fit = at(page, phone)
  stage = 'undrafted players'
  await go(page, '/nfl/draft-room?view=undrafted')
  await page.getByRole('button', { name: /^List: / }).first().click()
  await page.getByRole('heading', { name: phone ? 'Your list (2)' : 'Your list (1)' }).waitFor()
  await fit('undrafted players')
  await shoot(page, `${size}-undrafted`)
}

async function both(walk) {
  for (const [size, options] of [
    ['desktop', { viewport: { width: 1400, height: 900 } }],
    ['phone', { ...devices['iPhone 13'], viewport: { width: 440, height: 900 } }],
  ]) {
    const { browser, page } = await open(size, options)
    try {
      await walk(page, size, size === 'phone')
    } catch (e) {
      errors.push(`${size} (${stage}): ${e.message}`)
      await shoot(page, `${size}-failed`).catch(() => undefined)
    } finally {
      await browser.close()
    }
  }
}

try {
  await both(july)
  if (loop) {
    await until(/Final cutdown/)
    await both(cutdown)
    await until(/waiver wire/)
    await both(wire)
    await put('/nfl/gm/assistant', { area: 'squads', on: true }) // no stops for the squad all season
    await until(/Re-sign your players/)
    await both(resign)
    await until(/first wave/)
    await both(bids)
    await until(/second wave/)
    await both(results)
    await until(/draft/i)
    await both(draft)
    await until(/undrafted/i, 'next_event')
    await both(undrafted)
  } else console.log('no NFL season loop on this server: July only')
} catch (e) {
  errors.push(`${stage}: ${e.message}`)
}

console.log(`screenshots:\n${shots.join('\n')}`)
if (errors.length) {
  console.error(`ERRORS:\n${errors.join('\n')}`)
  process.exit(1)
}
console.log('NFL general manager checks passed')
