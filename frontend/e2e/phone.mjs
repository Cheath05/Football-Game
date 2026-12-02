// Adapted from footsim frontend/e2e/phone.mjs @124b08b
// The start page on a phone (iPhone 13: 390×844, touch): nothing wider than the screen, the hero
// in view on arrival, the roadmap M0–M9 when scrolled to, every tap target at least 44 px, and no
// browser errors. Saves screenshots of the first screen and of the whole page. Then, once the world
// is built, its pages (browse.mjs) with the same checks on each: the teams, a team, a player.
// Usage: node e2e/phone.mjs [base url] [screenshot dir]
// (defaults: the throwaway server on :8465, and the system's temporary folder)
import os from 'node:os'
import path from 'node:path'

import { chromium, devices } from 'playwright'

import { browseWorld } from './browse.mjs'
import { target } from './target.mjs'

const base = await target(process.argv[2])
const out = process.argv[3] || os.tmpdir()
const browser = await chromium.launch()
const context = await browser.newContext({ ...devices['iPhone 13'], viewport: { width: 390, height: 844 } })
const page = await context.newPage()
const errors = []
page.on('pageerror', (e) => errors.push(e.message))
// With no career loaded, the page's request for one gets a 409, as intended.
const expected = (m) => m.text().includes('409') && m.location().url.endsWith('/api/career')
page.on('console', (m) => m.type() === 'error' && !expected(m) && errors.push(m.text()))
const check = (ok, problem) => ok || errors.push(problem)

// Nothing wider than the screen: the page itself never scrolls sideways.
const fits = async (where) => {
  const [scroll, inner] = await page.evaluate(() => [document.scrollingElement.scrollWidth, window.innerWidth])
  check(scroll <= inner, `${where}: the page is ${scroll}px wide on a ${inner}px screen`)
}
// Everything on the page that can be tapped is at least 44 px each way.
const tappable = async (where) => {
  const small = await page.evaluate(() =>
    [...document.querySelectorAll('button, a[href], input, select, textarea, [role="button"], [role="tab"]')]
      .filter((el) => el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden')
      .map((el) => [el, el.getBoundingClientRect()])
      .filter(([, box]) => box.width < 44 || box.height < 44)
      .map(([el, box]) => `"${(el.getAttribute('aria-label') || el.textContent || el.tagName).trim().slice(0, 40)}" is ${Math.round(box.width)}×${Math.round(box.height)}`),
  )
  for (const problem of small) errors.push(`${where}: ${problem}`)
}

try {
  await page.goto(new URL('/', base).href)
  const hero = page.getByRole('heading', { name: 'CFB Coach', level: 1 })
  await hero.waitFor()
  await page.getByRole('region', { name: 'Your careers' }).getByRole('article').first().waitFor()
  const box = await hero.boundingBox()
  check(box && box.y >= 0 && box.y + box.height <= 844, `the hero's heading isn't on the first screen: ${JSON.stringify(box)}`)
  await fits('start page')
  await tappable('start page')
  const first = path.join(out, 'cfbcoach-phone-start.png')
  await page.screenshot({ path: first })

  // The roadmap, scrolled to.
  const roadmap = page.getByRole('region', { name: 'Roadmap' })
  await roadmap.getByRole('listitem').first().waitFor()
  await roadmap.getByRole('listitem').last().scrollIntoViewIfNeeded()
  for (let n = 0; n <= 9; n++) {
    check(await roadmap.getByText(`M${n}`, { exact: true }).isVisible(), `M${n} isn't on the roadmap`)
  }
  await fits('roadmap')
  const roadmapShot = path.join(out, 'cfbcoach-phone-roadmap.png')
  await page.screenshot({ path: roadmapShot })
  const whole = path.join(out, 'cfbcoach-phone-full.png')
  await page.screenshot({ path: whole, fullPage: true })
  console.log(`screenshots: ${first} ${roadmapShot} ${whole}`)

  // The world's pages, when there is a world: each fits the screen and has big enough targets.
  const at = async (where) => {
    await fits(where)
    await tappable(where)
  }
  const shots = await browseWorld({ page, base, out, prefix: 'cfbcoach-phone', check, at })
  if (shots.length) console.log(`screenshots: ${shots.join(' ')}`)
} catch (e) {
  errors.push(e instanceof Error ? e.message : String(e))
}
await browser.close()
console.log(errors.length ? `ERRORS:\n${errors.join('\n')}` : 'phone start page (and the world, if built) OK, no browser errors')
if (errors.length) process.exit(1)
