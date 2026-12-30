/** Takes the README's pictures from the demo build: `npm run build:demo`, then `npm run screenshots`. */
import { mkdirSync, readFileSync } from 'node:fs'
import { expect, test } from '@playwright/test'

const { tour } = JSON.parse(readFileSync('demo-data/meta.json', 'utf8'))
const p = `p/${tour.project}`
const OUT = '../docs/images'
interface Row { run_case_id: string; case_id: string; causes: string[] }
const rows: Row[] = JSON.parse(readFileSync('demo-data/replies.json', 'utf8'))[tour.project][`/runs/${tour.weak}/cases`].items
/** A miss that also led to an invented claim: the clearest single failure. */
const failure = rows.find((r) => r.causes.includes('retrieval_miss') && r.causes.includes('unsupported_claim'))!

const PICTURES: [name: string, path: string, start?: string, height?: number][] = [
  ['tour', './'],
  ['comparison', `${p}/compare?baseline=${tour.good}&candidate=${tour.weak}`],
  ['causes', `${p}/runs/${tour.weak}`, 'Why cases failed', 560],
  ['failed-case', `${p}/runs/${tour.weak}/cases/${failure.run_case_id}`, undefined, 1000],
  ['gate', `${p}/runs/${tour.weak}`, 'Release gate', 640],
]
mkdirSync(OUT, { recursive: true })

for (const colorScheme of ['light', 'dark'] as const)
  test.describe(colorScheme, () => {
    test.use({ colorScheme, timezoneId: 'UTC', reducedMotion: 'reduce' } as object)
    for (const [name, path, start, height = 800] of PICTURES)
      test(name, async ({ page }) => {
        await page.setViewportSize({ width: 1280, height })
        await page.goto(path)
        await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
        await expect(page.locator('.loading')).toHaveCount(0)
        await expect(page.getByText('Loading...')).toHaveCount(0)
        await page.evaluate(() => document.fonts.ready)
        if (start) await page.getByRole('heading', { name: start }).evaluate((h) => window.scrollTo(0, h.getBoundingClientRect().top + window.scrollY - 24))
        await page.screenshot({ path: `${OUT}/${name}-${colorScheme}.png` })
      })
  })
