import { readFileSync } from 'node:fs'
import { ADMIN_KEY, demo, expect, haveSession, signIn, test } from './setup'

test('release story: the weak version is understood and blocked, the fixed one passes', async ({ page }) => {
  await signIn(page, demo.key)
  await expect(page.getByRole('heading', { level: 1, name: 'Runs' })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Settings' })).toHaveCount(0)
  await page.getByRole('link', { name: 'support-assistant v2' }).click()

  // Why did it fail?
  const correctness = page.getByRole('group', { name: 'Results by evaluator' }).getByRole('row', { name: /^Correctness/ })
  await expect(correctness).toContainText('48 of 100')
  await expect(page.getByText('Simulated', { exact: true }).first()).toBeVisible()
  await correctness.getByRole('link', { name: '52 failed Correctness cases' }).click()
  await expect(page.getByText('Showing 52 of 100')).toBeVisible()
  await page.getByRole('link', { name: 'S015', exact: true }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'Case S015' })).toBeVisible()
  await expect(page.getByRole('table').getByRole('row', { name: /^Correctness/ })).toContainText(/Failed.*\w{5}/s)
  await page.getByRole('link', { name: 'Open the full trace' }).click()
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  await expect(page.getByRole('main')).toContainText('answer')

  // Is it worse than the version in use?
  await page.goto(`/app/p/${demo.project_id}/runs/${demo.runs.weak}`)
  await page.getByRole('link', { name: 'Compare with another run' }).click()
  await page.getByLabel('Baseline', { exact: true }).selectOption(demo.runs.good)
  const change = page.getByRole('group', { name: 'Change by evaluator' }).getByRole('row', { name: /^Correctness/ })
  await expect(change).toContainText('Regressed')
  await expect(change).toContainText('99 of 100')
  await expect(change).toContainText('48 of 100')

  // May it be released?
  for (const [run, verdict] of [[demo.runs.weak, 'Gate blocked'], [demo.runs.fixed, 'Gate passed']] as const) {
    await page.goto(`/app/p/${demo.project_id}/runs/${run}`)
    const gate = page.getByRole('region', { name: 'Release gate' })
    const past = gate.getByLabel('Decision').getByRole('option')
    await expect(gate.getByText(verdict)).toBeVisible()
    const before = Math.max(1, await past.count())
    await gate.getByRole('button', { name: 'Check again' }).click()
    const dialog = page.getByRole('dialog')
    await dialog.getByLabel('Policy').selectOption({ label: 'support-release v1' })
    await dialog.getByLabel('Baseline').selectOption(demo.runs.good)
    await dialog.getByRole('button', { name: 'Check the gate' }).click()
    await expect(dialog).toHaveCount(0)
    await expect(past).toHaveCount(before + 1)
    await expect(gate.getByText(verdict)).toBeVisible()
  }
  const download = page.waitForEvent('download')
  await page.getByText('Export', { exact: true }).click()
  await page.getByRole('button', { name: 'Markdown' }).click()
  expect(readFileSync(await (await download).path(), 'utf8')).toContain('PASS')
})

const CASES = [
  { case_id: 'E1', input: 'How many working days does standard delivery take?', expected_output: 'Standard delivery takes 3 to 5 working days.', metadata: { required_terms: ['3 to 5'] } },
  { case_id: 'E2', input: 'What is the cutoff to order for next day express?', expected_output: 'Order before 2 pm.', metadata: { required_terms: ['2 pm'] }, tags: ['long-tag'.repeat(15)] },
]
const file = (text: string) => ({ name: 'cases.jsonl', mimeType: 'application/jsonl', buffer: Buffer.from(text) })
const lines = CASES.map((c) => JSON.stringify(c)).join('\n')

test('import, publish, configure, run and gate from an empty project', async ({ page }) => {
  const name = `Browser test ${Date.now()}`
  await signIn(page, ADMIN_KEY)
  await page.getByRole('button', { name: 'New project' }).click()
  await page.getByLabel('Name').fill(name)
  await page.getByLabel('Environment').fill('test')
  await page.getByRole('button', { name: 'Create project' }).click()
  await page.getByRole('link', { name }).click()
  const nav = page.getByRole('navigation', { name: 'Project' })

  await nav.getByRole('link', { name: 'Datasets' }).click()
  await page.getByRole('button', { name: 'New dataset' }).click()
  await page.getByLabel('Name').fill('delivery')
  await page.getByRole('button', { name: 'Create dataset' }).click()
  await page.getByLabel('Case file').setInputFiles(file(`${lines}\n{"case_id": "E3"}`))
  await expect(page.getByRole('row', { name: /^3 input/ })).toBeVisible()
  await expect(page.getByRole('button', { name: /^Import/ })).toHaveCount(0)
  await page.getByLabel('Case file').setInputFiles(file(lines))
  await expect(page.getByText('2 of 2 cases can be imported')).toBeVisible()
  await page.getByRole('radio').first().check()
  await page.getByRole('button', { name: 'Import 2 cases' }).click()
  await page.getByRole('button', { name: 'Publish' }).click()
  await page.getByRole('button', { name: 'Publish version' }).click()
  await expect(page.getByText('Published', { exact: true })).toBeVisible()

  await nav.getByRole('link', { name: 'Configurations' }).click()
  await page.getByRole('link', { name: 'New configuration' }).click()
  await page.getByLabel('Name', { exact: true }).fill('assistant')
  await page.getByLabel('How to reach the app').selectOption('python')
  await page.getByLabel('Function').fill('demo.support_assistant.app:answer_good')
  await page.getByRole('checkbox', { name: /^Required terms/ }).check()
  await page.getByLabel('Model', { exact: true }).fill('mock')
  await page.getByRole('button', { name: 'Save configuration' }).click()
  await expect(page.getByText('assistant v1 is saved.')).toBeVisible()

  await nav.getByRole('link', { name: 'Policies' }).click()
  await page.getByRole('link', { name: 'New policy' }).click()
  await page.getByLabel('Name').fill('strict')
  await page.getByLabel('Required terms (%)').fill('90')
  await page.getByRole('button', { name: 'Save policy' }).click()
  await expect(page.getByText('strict v1 is saved.')).toBeVisible()

  await nav.getByRole('link', { name: 'Configurations' }).click()
  await page.getByRole('link', { name: 'Start a run with assistant v1' }).click()
  await page.getByLabel('Dataset').selectOption({ label: 'delivery v1, 2 cases' })
  await page.getByRole('button', { name: 'Start run' }).click()
  await expect(page.getByText('Completed', { exact: true })).toBeVisible({ timeout: 40_000 }) // no reload: the page follows the run
  await expect(page.getByRole('row', { name: /^Required terms/ })).toContainText('2 of 2')

  const runPage = page.url()
  await page.getByRole('button', { name: 'Check the gate' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Policy').selectOption({ label: 'strict v1' })
  await dialog.getByRole('button', { name: 'Check the gate' }).click()
  await expect(page.getByText(/^Gate (passed|blocked)$/)).toBeVisible()

  await page.goto(runPage)
  await page.getByRole('link', { name: 'E2', exact: true }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'Case E2' })).toBeVisible()
  await page.setViewportSize({ width: 375, height: 800 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth), 'a long tag wraps on a phone').toBeLessThanOrEqual(375)
})

test('signing out ends the session', async ({ page, request }) => {
  await signIn(page, demo.key)
  const [cookie] = await page.context().cookies()
  expect(cookie).toMatchObject({ httpOnly: true, sameSite: 'Strict' })
  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page.getByLabel('API key')).toBeVisible()
  const old = await request.get('/runs', { headers: { Cookie: `${cookie!.name}=${cookie!.value}` } })
  expect(old.status()).toBe(401) // ended on the server, not only forgotten here
  await page.goto(`/app/p/${demo.project_id}/runs`)
  await expect(page.getByLabel('API key')).toBeVisible()
})

test('a revoked key sends an open page to sign-in, and back to the same page', async ({ page, request }) => {
  const admin = { headers: { Authorization: `Bearer ${ADMIN_KEY}` }, maxRetries: 2 } // the server closes a connection that was idle
  const keys = `/projects/${demo.project_id}/api-keys`
  const { key } = await (await request.post(keys, { ...admin, data: { name: 'to revoke', scopes: ['read'] } })).json()
  await haveSession(page, key)
  // The whole page first: a part that still loads would meet the revoked key and open sign-in before the click below.
  await page.goto(`/app/p/${demo.project_id}/runs/${demo.runs.good}`, { waitUntil: 'networkidle' })
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('support-assistant v1')
  const { items } = await (await request.get(`${keys}?limit=200`, admin)).json()
  const { id } = items.find((k: { last4: string }) => k.last4 === key.slice(-4))
  await request.post(`${keys}/${id}/revoke`, admin)
  await page.getByRole('link', { name: 'Datasets' }).click()
  await expect(page.getByText('Your session has ended. Sign in again.')).toBeVisible()
  await page.getByLabel('API key').fill(demo.key)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'Datasets' })).toBeVisible()
})

test('the main path works with the keyboard alone', async ({ page }) => {
  await page.goto('/app/')
  await page.getByLabel('API key').focus()
  await page.keyboard.type(demo.key)
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { level: 1, name: 'Runs' })).toBeVisible()
  await page.goto(`/app/p/${demo.project_id}/datasets`)
  await expect(page.getByRole('heading', { level: 2 }).first()).toBeVisible()
  await page.keyboard.press('Tab')
  await expect(page.getByRole('link', { name: 'Skip to content' })).toBeFocused()
  await page.keyboard.press('Enter')
  await page.keyboard.press('Tab')
  await expect(page.getByRole('link', { name: 'Proposed cases' })).toBeFocused()
  await page.keyboard.press('Tab')
  const open = page.getByRole('button', { name: 'New dataset' })
  await expect(open).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('dialog').getByLabel('Name')).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expect(open).toBeFocused()
})
