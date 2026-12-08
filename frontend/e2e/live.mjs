// The live game viewer (M4), on a computer (1400×900) and on a phone (375×812, touch), against the
// stand-in server (e2e/mock-live.mjs): from the exhibition's Watch (coaching the home team) to
// /live/$id; the scorebug and the field; watching at 8× in full mode; taking the offense's calls and
// making one from the sheet's playbook, then seeing it in the log; switching to highlights; a timeout;
// the connection dropped once and resumed; Finish, and the final report. On the phone, at each step:
// nothing wider than the 375 px screen and every tap target at least 44 px. Saves screenshots.
// With --real, the server's own live session plays the game (no stand-in; the dropped connection
// isn't forced, and the play called is the playbook's first pass). Skipped, saying so, while the
// server's world isn't built (the exhibition's team picker needs it).
// Usage: node e2e/live.mjs [base url] [screenshot dir] [--real]
// (defaults: the throwaway server on :8465, and the system's temporary folder)
import os from 'node:os'
import path from 'node:path'

import { chromium, devices } from 'playwright'

import { installMockLive } from './mock-live.mjs'
import { target } from './target.mjs'

const real = process.argv.includes('--real')
const [baseArg, outArg] = process.argv.slice(2).filter((a) => !a.startsWith('--'))
const base = await target(baseArg)
const out = outArg || os.tmpdir()
const world = await (await fetch(new URL('/api/world', base))).json()
if (!world.built) {
  console.log("the world isn't built (cfbcoach build-world): skipping the live viewer")
  process.exit(0)
}
if (real) {
  const probe = await fetch(new URL('/api/live', base), { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' })
  if (probe.status === 404 || probe.status === 405) {
    console.error(`ERRORS:\nthe server has no live games yet: POST /api/live answered ${probe.status}`)
    process.exit(1)
  }
}

const errors = []
const check = (ok, problem) => ok || errors.push(problem)
for (const [size, options, phone] of [
  ['desktop', { viewport: { width: 1400, height: 900 } }, false],
  ['phone', { ...devices['iPhone 13'], viewport: { width: 375, height: 812 } }, true],
]) {
  const browser = await chromium.launch()
  try {
    await walk(size, await browser.newContext(options), phone)
  } catch (e) {
    errors.push(`${size}: ${e instanceof Error ? e.message : String(e)}`)
  }
  await browser.close()
}
console.log(errors.length ? `ERRORS:\n${errors.join('\n')}` : `live viewer OK on a computer and a phone (${real ? 'the real server' : 'the stand-in server'}), no browser errors`)
if (errors.length) process.exit(1)

async function walk(size, context, phone) {
  const page = await context.newPage()
  const where = (step) => `${size}, ${step}`
  page.on('pageerror', (e) => errors.push(`${size}: ${e.message}`))
  const expected = (m) => m.text().includes('409') && m.location().url.endsWith('/api/career')
  page.on('console', (m) => m.type() === 'error' && !expected(m) && errors.push(`${size}: ${m.text()} (${m.location().url})`))
  // The commands the page sends: the stand-in's record, or the real socket's frames.
  const sent = []
  let mock = null
  if (real) {
    page.on('websocket', (ws) => ws.on('framesent', (frame) => sent.push(JSON.parse(String(frame.payload)))))
  } else {
    await page.route('**/api/playbooks', async (route) => route.fulfill({ json: JSON.parse(await (await import('node:fs/promises')).readFile(new URL('./fixtures/playbooks.json', import.meta.url), 'utf8')) }))
    mock = await installMockLive(page, { dropAfter: 6 })
  }
  const commands = () => (mock ? mock.commands : sent)
  const started = page.waitForRequest((r) => new URL(r.url()).pathname === '/api/live' && r.method() === 'POST')

  const settle = () => page.evaluate(() => Promise.all(document.getAnimations().map((a) => a.finished))).catch(() => undefined)
  const shots = []
  const shoot = async (name) => {
    await settle()
    const file = path.join(out, `cfbcoach-live-${size}-${name}.png`)
    await page.screenshot({ path: file })
    shots.push(file)
  }
  const at = async (step) => {
    if (!phone) return
    await settle()
    const [scroll, inner] = await page.evaluate(() => [document.scrollingElement.scrollWidth, window.innerWidth])
    check(scroll <= inner, `${where(step)}: the page is ${scroll}px wide on a ${inner}px screen`)
    const small = await page.evaluate(() =>
      [...document.querySelectorAll('button, a[href], input, select, textarea, summary, [role="button"], [role="radio"], [role="switch"]')]
        .filter((el) => el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden')
        .map((el) => [el, el.getBoundingClientRect()])
        .filter(([, box]) => box.width < 44 || box.height < 44)
        .map(([el, box]) => `"${(el.getAttribute('aria-label') || el.textContent || el.tagName).trim().slice(0, 40)}" is ${box.width.toFixed(1)}×${box.height.toFixed(1)}`),
    )
    for (const problem of small) errors.push(`${where(step)}: ${problem}`)
  }
  const log = page.getByRole('list', { name: 'Play log' }).locator('[data-play]')
  const sheetOpen = async () => (await page.getByRole('dialog').getByRole('button', { name: 'AI call', exact: true }).count()) > 0
  /** Answer the open sheet with a picture card: by ``how`` ('simple': the card for ``what``, an
   * intent such as "Short pass" or "Stop the run"; 'list': the playbook's card for the play
   * ``what``, or the first pass on the real server), then "Call it". Returns whether it was the
   * sheet asked for (an offense or defense call), else lets the AI call it. */
  const answer = async (unit, how, what, shot) => {
    const sheet = page.getByRole('dialog')
    await at('call sheet')
    const right = (await page.getByRole('dialog', { name: new RegExp(unit === 'offense' ? '^Your offense' : '^Your defense') }).count()) > 0 &&
      (await sheet.getByRole('radio', { name: 'Simple' }).count()) > 0
    if (!right) {
      await sheet.getByRole('button', { name: 'AI call', exact: true }).click()
      return false
    }
    if (shot) await shoot(`${shot}-sheet`)
    let card
    if (how === 'simple') {
      card = sheet.getByRole('button', { name: new RegExp(`^${what}:`) })
    } else {
      await sheet.getByRole('radio', { name: unit === 'offense' ? 'All plays' : 'All calls' }).click()
      if (unit === 'offense') {
        await sheet.getByRole('radio', { name: 'PASS', exact: true }).click()
        card = real ? sheet.locator('.cc-call-formation .cc-call-card') : sheet.getByRole('button', { name: new RegExp(`^${what}:`) })
      } else card = sheet.getByRole('button', { name: /^DC's call:/ })
    }
    if ((await card.count()) === 0) card = sheet.locator('.cc-call-card') // the real server may not have that intent now
    await card.first().click()
    await sheet.getByRole('button', { name: 'Call it', exact: true }).waitFor()
    if (shot) await shoot(`${shot}-detail`)
    await at('call detail')
    await sheet.getByRole('button', { name: 'Call it', exact: true }).click()
    await page.waitForFunction(() => !document.querySelector('[role="dialog"] .cc-call-foot'), null, { timeout: 5000 }).catch(() => undefined)
    return true
  }
  /** Wait for ``n`` plays in the log, answering any sheet on the way (the AI's call). */
  const logged = async (n, why, timeout = 60_000) => {
    const deadline = Date.now() + timeout
    while ((await log.count()) < n) {
      if (Date.now() > deadline) {
        throw new Error(`${why}: the log stayed at ${await log.count()} plays, not ${n} (next sent ${commands().filter((c) => c.type === 'next').length} times)`)
      }
      if (await sheetOpen()) await page.getByRole('dialog').getByRole('button', { name: 'AI call', exact: true }).click().catch(() => undefined)
      await page.waitForTimeout(100)
    }
  }
  /** Do something on the page, answering any sheet in the way first (the AI's call). */
  const clear = async () => {
    while (await sheetOpen()) {
      await page.getByRole('dialog').getByRole('button', { name: 'AI call', exact: true }).click({ timeout: 2000 }).catch(() => undefined)
      await page.getByRole('dialog').waitFor({ state: 'hidden', timeout: 3000 }).catch(() => undefined)
    }
  }
  /** Click ``locator`` once nothing covers it: a sheet can open (the real server's next snap asks)
   * between clearing it and the click, and its overlay takes the click; clear it and try again. */
  const press = async (locator) => {
    for (let tries = 0; ; tries++) {
      await clear()
      const done = await locator.click({ timeout: 2500 }).then(() => true, () => false)
      if (done) return
      if (tries > 20) throw new Error(`couldn't click ${locator}: something kept covering it`)
    }
  }

  // The exhibition's Watch: Montana State at Georgia, coaching Georgia.
  await page.goto(new URL('/exhibition', base).href)
  for (const [side, search, option] of [['Away', 'Montana State', 'Montana State Bobcats'], ['Home', 'Georgia', 'Georgia Bulldogs']]) {
    await page.getByRole('button', { name: new RegExp(`^${side} team`) }).click()
    await page.getByRole('dialog').getByRole('textbox', { name: 'Search teams' }).fill(search)
    await page.getByRole('dialog').getByRole('button', { name: option, exact: true }).click()
    await page.getByRole('dialog').waitFor({ state: 'hidden' })
  }
  await page.getByRole('radiogroup', { name: 'Coach' }).getByRole('radio', { name: 'Home' }).click()
  await page.getByRole('button', { name: 'Watch', exact: true }).click()
  // The stand-in names its game mock-1; the real server picks an id.
  await page.waitForURL((url) => (real ? /^\/live\/[^/]+$/.test(url.pathname) : url.pathname === '/live/mock-1'))
  const body = (await started).postDataJSON()
  check(body?.user_side === 'home' && body?.exhibition?.home === 'georgia' && body?.exhibition?.away === 'montana-state', `${where('watch')}: POST /api/live sent ${JSON.stringify(body)}`)

  // The viewer: scorebug, field, controls; 8× in full mode.
  await page.locator('.cc-bug').waitFor()
  check(await page.locator('canvas.cc-live-canvas').isVisible(), `${where('viewer')}: no field`)
  await press(page.getByRole('radiogroup', { name: 'Speed' }).getByRole('radio', { name: '8×' }))
  await logged(2, 'watching')
  await at('watching')
  await shoot('field')
  const painted = await page.locator('canvas.cc-live-canvas').evaluate((c) => {
    const ctx = c.getContext('2d')
    const { data } = ctx.getImageData(Math.floor(c.width / 2), Math.floor(c.height / 2), 1, 1)
    return data[3] > 0
  })
  check(painted, `${where('viewer')}: the field isn't drawn`)

  // Taking the offense's calls: the next Georgia snap asks, and a playbook call shows in the log.
  // An exhibition starts with the user calling the offense, the AI the defense: "You call" shows it.
  const caller = (unit) => page.getByRole('group', { name: 'You call' }).getByRole('button', { name: new RegExp(`^${unit}`) })
  check((await caller('Offense').getAttribute('aria-pressed')) === 'true', `${where('callers')}: the exhibition doesn't start with the user calling the offense`)
  check((await caller('Defense').getAttribute('aria-pressed')) === 'false', `${where('callers')}: the exhibition starts with the user calling the defense`)
  // Calls through the picture sheet: one through Simple mode (an intent's card), one from the
  // full playbook; the sheet's first look is screenshotted.
  const calls = () => commands().filter((c) => c.type === 'call' && c.offense)
  const takeCall = async (unit, how, what, shot, count) => {
    const until = Date.now() + 120_000
    while (Date.now() < until && count() === 0) {
      if (await sheetOpen()) {
        await answer(unit, how, what, shot)
      } else await page.waitForTimeout(100)
    }
    return count() > 0
  }
  check(await takeCall('offense', 'simple', 'Short pass', 'offense', () => calls().length), `${where('call')}: no play was called through Simple mode`)
  const before = calls().length
  check(await takeCall('offense', 'list', 'Mesh', null, () => calls().length - before), `${where('call')}: no play was called from the full playbook`)
  const calledMesh = () => commands().some((c) => c.type === 'call' && (real ? c.offense : c.offense?.play === 'mesh'))
  check(calledMesh(), `${where('call')}: no play call was sent from the sheet`)
  await press(caller('Offense'))
  check(commands().some((c) => c.type === 'caller' && c.offense === 'ai'), `${where('callers')}: handing the offense back wasn't sent`)
  // The defense: a call through Simple mode, its sheet screenshotted.
  await press(caller('Defense'))
  const defCalls = () => commands().filter((c) => c.type === 'call' && c.defense).length
  check(await takeCall('defense', 'simple', 'Stop the pass', 'defense', defCalls), `${where('defense')}: no defensive call was made`)
  await press(caller('Defense'))
  await clear()
  if (!real) await page.getByRole('list', { name: 'Play log' }).getByText(/Mesh/).first().waitFor({ timeout: 60_000 })

  // Dropped once (after the 6th snap) and resumed: the log carries on past it.
  await logged(9, real ? 'nine plays' : 'after the reconnect')

  // Highlights: the skipped snaps go straight into the log.
  await press(page.getByRole('radiogroup', { name: 'Mode' }).getByRole('radio', { name: 'Highlights' }))
  check(commands().some((c) => c.type === 'mode' && c.mode === 'highlights'), `${where('highlights')}: the mode wasn't sent`)
  // A timeout, between snaps: the home team's pips go down by one (the real game may have used
  // some already, and refuses a timeout before a kickoff or a try: then it's tried again later).
  const timeout = page.getByRole('button', { name: /^Timeout/ })
  const pips = page.locator('.cc-bug-team[data-side="home"] .cc-bug-pips')
  const left = async () => Number((await pips.getAttribute('aria-label'))?.match(/^(\d+)/)?.[1] ?? NaN)
  for (let tries = 0; ; tries++) {
    await clear()
    const ready = await page.waitForFunction(() => [...document.querySelectorAll('button')].some((b) => /^Timeout/.test(b.textContent ?? '') && !b.disabled), null, { timeout: 5000 }).then(() => true, () => false)
    if (ready && !(await sheetOpen())) {
      const before = await left()
      if (!real) check(before === 3, `${where('timeout')}: ${before} timeouts before, not 3`)
      await timeout.click({ timeout: 5000 }).catch(() => undefined)
      const taken = await pips.and(page.locator(`[aria-label="${before - 1} timeouts left"]`)).waitFor({ timeout: real ? 5000 : 30_000 }).then(() => true, () => false)
      if (taken) break
    }
    if (tries > 20) throw new Error('the timeout was never taken')
  }
  await at('highlights')
  await shoot('highlights')
  for (const tab of ['Box', 'Drives', 'Plays']) {
    await press(page.getByRole('radiogroup', { name: 'Live report' }).getByRole('radio', { name: tab }))
    await at(`tab ${tab}`)
  }

  // Finish: the rest at once, then the final report.
  await press(page.getByRole('button', { name: 'Finish game' }))
  await page.locator('.cc-scoreboard').waitFor({ timeout: 30_000 })
  check((await page.locator('.cc-sb-final').textContent())?.includes('FINAL'), `${where('final')}: no final score`)
  check(await page.getByRole('button', { name: 'Back to the exhibition' }).isVisible(), `${where('final')}: no way back`)
  await at('final')
  await shoot('final')
  console.log(`${size}: ${commands().filter((c) => c.type === 'next').length} snaps asked for; screenshots: ${shots.join(' ')}`)
  await context.close()
}
