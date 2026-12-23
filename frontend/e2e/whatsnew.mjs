// The version tag's window: what's new and how to play. From the start page's version tag, on a
// computer (1400×900) and on a phone (iPhone 13: 390×844, touch): the window opens; What's new
// lists the updates newest first with the running version marked; the build details have the line
// for a bug report (and, on the computer, Copy for a bug report puts it on the clipboard); How to
// play lists its sections, opens one and searches. On the phone the window fills the screen, nothing
// in it scrolls sideways and every tap target in it (and the tag itself) is at least 44 px. Saves
// screenshots of both tabs at each size. Needs no career and no world.
// Usage: node e2e/whatsnew.mjs [base url] [screenshot dir]
// (defaults: the throwaway server on :8465, and the system's temporary folder)
import { readFileSync } from 'node:fs'
import os from 'node:os'
import path from 'node:path'

import { chromium, devices } from 'playwright'

import { target } from './target.mjs'

const base = await target(process.argv[2])
const newest = readFileSync(new URL('../../data/changelog.yaml', import.meta.url), 'utf8').match(/^- version: "(\d+\.\d+)"/m)[1]
const out = process.argv[3] || os.tmpdir()
const browser = await chromium.launch()
const errors = []
const check = (ok, problem) => ok || errors.push(problem)
const shots = []

async function run(where, contextOptions) {
  const context = await browser.newContext(contextOptions)
  if (where === 'desktop') await context.grantPermissions(['clipboard-read', 'clipboard-write'], { origin: new URL(base).origin })
  const page = await context.newPage()
  page.on('pageerror', (e) => errors.push(`${where}: ${e.message}`))
  // With no career loaded, the page's request for one gets a 409, as intended.
  const expected = (m) => m.text().includes('409') && m.location().url.endsWith('/api/career')
  page.on('console', (m) => m.type() === 'error' && !expected(m) && errors.push(`${where}: ${m.text()}`))
  const phone = where === 'phone'

  // Everything in the window that can be tapped is at least 44 px each way.
  const tappable = async (label) => {
    const small = await page.evaluate(() =>
      [...document.querySelectorAll('[role="dialog"] :is(button, a[href], input, select, textarea, [role="button"], [role="tab"])')]
        .filter((el) => el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden')
        .map((el) => [el, el.getBoundingClientRect()])
        .filter(([, box]) => box.width < 44 || box.height < 44)
        .map(([el, box]) => `"${(el.getAttribute('aria-label') || el.textContent || el.tagName).trim().slice(0, 40)}" is ${Math.round(box.width)}×${Math.round(box.height)}`),
    )
    for (const problem of small) errors.push(`${where}, ${label}: ${problem}`)
  }
  // Nothing in the window (or the page) is wider than the screen.
  const fits = async (label) => {
    const wide = await page.evaluate(() => {
      const problems = []
      const doc = document.scrollingElement
      if (doc.scrollWidth > window.innerWidth) problems.push(`the page is ${doc.scrollWidth}px wide on a ${window.innerWidth}px screen`)
      for (const el of document.querySelectorAll('.cc-whatsnew, .cc-whatsnew .mantine-Modal-body, .cc-whatsnew .mantine-ScrollArea-viewport')) {
        if (el.scrollWidth > el.clientWidth + 1) problems.push(`${el.className.split(' ')[0]} scrolls sideways (${el.scrollWidth} > ${el.clientWidth})`)
      }
      return problems
    })
    for (const problem of wide) errors.push(`${where}, ${label}: ${problem}`)
  }

  try {
    await page.goto(new URL('/start', base).href) // the start page, with or without a career loaded
    await page.getByRole('heading', { name: 'CFB Coach', level: 1 }).waitFor()
    const tag = page.getByRole('contentinfo').getByRole('button', { name: /^What's new and how to play/ })
    await tag.waitFor()
    if (phone) {
      const box = await tag.boundingBox()
      check(box && box.width >= 44 && box.height >= 44, `phone: the version tag is ${box && `${Math.round(box.width)}×${Math.round(box.height)}`}, under 44 px`)
    }
    await tag.click()

    const dialog = page.getByRole('dialog', { name: "What's new and how to play" })
    await dialog.waitFor()
    if (phone) {
      const box = await dialog.boundingBox()
      check(box && Math.round(box.width) === 390 && Math.round(box.height) >= 840, `phone: the window isn't full screen: ${JSON.stringify(box)}`)
    }
    // Dark like the rest of the game.
    const background = await page.locator('.cc-whatsnew').evaluate((el) => getComputedStyle(el).backgroundColor)
    const [r, g, b] = (background.match(/\d+/g) || []).map(Number)
    check(r + g + b < 200, `${where}: the window isn't dark (${background})`)

    // What's new: the entries, newest first, with the running version marked.
    await dialog.getByRole('tab', { name: "What's new", selected: true }).waitFor()
    await dialog.getByTestId('changelog-entry').first().waitFor()
    const entries = await dialog.getByTestId('changelog-entry').allInnerTexts()
    const versions = entries.map((text) => text.match(/^v(\d+)\.(\d+)/)).filter(Boolean).map((m) => [Number(m[1]), Number(m[2])])
    check(versions.length === entries.length && entries.length >= 5, `${where}: ${entries.length} entries, ${versions.length} with a version`)
    check(versions.every((v, i) => i === 0 || v[0] < versions[i - 1][0] || (v[0] === versions[i - 1][0] && v[1] < versions[i - 1][1])), `${where}: the entries aren't newest first: ${versions.map((v) => v.join('.')).join(' ')}`)
    check(versions[0].join('.') === newest, `${where}: the newest entry isn't v${newest}: ${entries[0].slice(0, 40)}`)
    const current = await dialog.locator('[data-testid="changelog-entry"][data-current]').count()
    check(current === 1, `${where}: ${current} entries marked as the running version, not 1`)
    const heading = await dialog.getByText(/^You're on v\d+\.\d+/).innerText()
    console.log(`${where}: ${heading}; ${entries.length} entries`)
    if (phone) {
      await fits("What's new")
      await tappable("What's new")
    }
    const newShot = path.join(out, `whatsnew-${where}-new.png`)
    await page.screenshot({ path: newShot })
    shots.push(newShot)

    // The build details, with the line for a bug report.
    await dialog.getByRole('button', { name: 'Build details' }).click()
    const details = dialog.getByTestId('build-details')
    await details.getByText(/^For a bug report: CFB Coach /).waitFor()
    if (!phone) {
      await dialog.getByRole('button', { name: 'Copy for a bug report' }).click()
      await dialog.getByRole('button', { name: 'Copied' }).waitFor({ timeout: 3000 })
      const clip = await page.evaluate(() => navigator.clipboard.readText())
      check(/^CFB Coach (v\d+\.\d+|[0-9a-f]{7,})/.test(clip), `the copied line is "${clip}"`)
    }
    await dialog.getByRole('button', { name: 'Hide build details' }).click()

    // How to play: the sections, one opened, and the search.
    await dialog.getByRole('tab', { name: 'How to play' }).click()
    const topics = dialog.getByTestId('help-topic')
    await topics.first().waitFor()
    const titles = await dialog.locator('[data-testid="help-topic"] .mantine-Accordion-control').allInnerTexts()
    check(titles.length >= 12, `${where}: ${titles.length} guide sections`)
    for (const want of ['Starting a career', 'Calling plays', 'Recruiting', 'The transfer portal', 'Football basics', 'Tips']) {
      check(titles.some((t) => t.startsWith(want)), `${where}: no "${want}" section in the guide`)
    }
    await dialog.getByRole('button', { name: /^Football basics/ }).click()
    await dialog.getByText(/four tries \(downs\) to move the ball 10 yards/).waitFor()
    if (phone) {
      await fits('How to play')
      await tappable('How to play')
    }
    await page.waitForTimeout(500) // the section's opening animation
    const guideShot = path.join(out, `whatsnew-${where}-guide.png`)
    await page.screenshot({ path: guideShot })
    shots.push(guideShot)

    const search = dialog.getByRole('searchbox', { name: 'Search the guide' })
    await search.fill('withdraw offer')
    await dialog.getByText(/You can withdraw an offer/).waitFor() // the one match opens by itself
    const found = await topics.count()
    check(found === 1, `${where}: "withdraw offer" matches ${found} sections, not 1`)
    await search.fill('zzzz nothing')
    await dialog.getByText(/Nothing in the guide matches/).waitFor()
    await search.fill('')

    await dialog.getByRole('button', { name: 'Close' }).click()
    await dialog.waitFor({ state: 'hidden' })
  } catch (e) {
    errors.push(`${where}: ${e instanceof Error ? e.message : String(e)}`)
  }
  await context.close()
}

await run('desktop', { viewport: { width: 1400, height: 900 } })
await run('phone', { ...devices['iPhone 13'], viewport: { width: 390, height: 844 } })
await browser.close()
console.log(`screenshots: ${shots.join(' ')}`)
console.log(errors.length ? `ERRORS:\n${errors.join('\n')}` : "what's new and how to play OK on a computer and a phone, no browser errors")
if (errors.length) process.exit(1)
