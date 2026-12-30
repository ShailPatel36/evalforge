import { demo, expect, haveSession, signIn, test } from './setup'

const p = `/app/p/${demo.project_id}`

test('a failure is understood, proposed as a test case and approved into a draft', async ({ page }) => {
  await signIn(page, demo.key)
  await page.goto(`${p}/runs/${demo.runs.weak}`)
  const causes = page.getByRole('region', { name: 'Why cases failed' }).getByRole('row')
  await expect(causes.nth(1)).toContainText('Right document not found') // the most common cause comes first
  await causes.nth(1).getByRole('link').click()
  await expect(page.getByText('Showing 46 of 100')).toBeVisible()
  await page.getByRole('link', { name: 'S002', exact: true }).click()
  await expect(page.getByRole('heading', { level: 1, name: 'Case S002' })).toBeVisible()
  await expect(page.getByRole('main')).toContainText('Not found: delivery-times')

  const id = `E${Date.now().toString(36)}` // so the story can be told twice on the same data
  await page.getByRole('link', { name: 'Make this a test case' }).click()
  await expect(page.getByLabel('Dataset')).toHaveValue(/.+/)
  await expect(page.getByLabel('Question')).toHaveValue(/next day express/)
  await page.getByLabel('Case ID').fill(id)
  await page.getByLabel('Why it is worth testing').fill('The search missed the article')
  await page.getByLabel('Your name').fill('Test person')
  await page.getByRole('button', { name: 'Propose this case' }).click()
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(`Proposed case ${id}`)

  const clone = page.getByRole('button', { name: /^Clone support v\d+ to a new draft$/ })
  await expect(clone.or(page.getByLabel('Add it to'))).toBeVisible()
  if (await clone.isVisible()) await clone.click()
  await page.getByRole('button', { name: 'Approve' }).click()
  await expect(page.getByText(/^Approved by Test person/)).toBeVisible()
  await page.getByRole('main').getByRole('link', { name: /^support v\d+$/ }).click()
  await expect(page.getByText('Draft', { exact: true })).toBeVisible()
  const more = page.getByRole('button', { name: 'Show more' })
  const rows = page.getByRole('row')
  while (await more.isVisible()) {
    const before = await rows.count()
    await more.click()
    await expect.poll(() => rows.count()).toBeGreaterThan(before) // on the last page the button goes away
  }
  const added = page.getByRole('row', { name: new RegExp(id) })
  await added.getByRole('link', { name: 'Made from a trace' }).click()
  await expect(page.getByRole('link', { name: 'Make this a test case' })).toBeVisible()
})

test('the step where the weak agent went wrong is named', async ({ page }) => {
  await haveSession(page, demo.key)
  await page.goto(`${p}/runs/${demo.agent.runs.weak}`)
  await page.getByRole('region', { name: 'Why cases failed' }).getByRole('link', { name: 'Wrong tool use' }).click()
  await page.getByRole('link', { name: 'A09', exact: true }).click()
  await expect(page.getByRole('row', { name: /^Tool path/ })).toContainText('Step 2: create_ticket is not part of an accepted path')
  await page.getByRole('link', { name: 'See the tool calls' }).click()
  await expect(page.getByRole('heading', { level: 3, name: 'create_ticket' })).toBeInViewport()
})

// The ratings below are made up for this test. They are not a calibration of anything.
test('two people rate answers without seeing where they come from, and too few ratings give no kappa', async ({ page }) => {
  await haveSession(page, demo.key)
  await page.goto(`${p}/reviews/new`)
  await page.getByLabel('Name').fill(`Browser test ${Date.now()}`)
  await page.getByLabel('Reviewers').fill('Test one\nTest two')
  for (const run of [/^support-assistant v1/, /^support-assistant v2/]) await page.getByRole('checkbox', { name: run }).first().check()
  await page.getByLabel('Most answers').fill('2')
  await page.getByRole('button', { name: 'Create review' }).click()

  const answers = page.waitForResponse((r) => /\/review-items\/[^/]+\?/.test(r.url()))
  await page.getByRole('link', { name: 'Start as Test one' }).click()
  const sent = await (await answers).text()
  for (const secret of [...Object.values(demo.runs), 'support-assistant', 'Simulated judge']) expect(sent).not.toContain(secret)
  for (const who of ['Test one', 'Test two']) {
    if (who === 'Test two') await page.getByRole('link', { name: 'Start as Test two' }).click()
    for (const n of [1, 2]) {
      await expect(page.getByRole('heading', { level: 1 })).toHaveText(`Answer ${n} of 2`)
      await expect(page.getByText('What the reviewers said')).toHaveCount(0)
      await page.keyboard.press('1')
      await page.keyboard.press('4')
      await page.keyboard.press('Enter')
    }
    await expect(page.getByText(`Every answer is rated. Thank you, ${who}.`)).toBeVisible()
  }
  await page.getByRole('link', { name: 'Compare the judges with the reviewers' }).click()
  await expect(page.getByText('The judges stay hidden until this review is finished')).toBeVisible()
  await expect(page.getByRole('table')).toHaveCount(0)
  await page.getByRole('link', { name: /^Back to Browser test/ }).click()
  await page.getByRole('button', { name: 'Finish review' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Finish review' }).click()
  await expect(page.getByText(/This review was finished on/)).toBeVisible()
  await page.getByRole('link', { name: 'Compare the judges with the reviewers' }).click()
  const correct = page.getByRole('table', { name: 'Is the answer correct?' })
  await expect(correct).toContainText(/\d of 2 \(/)
  await expect(correct).toContainText('Not available')
  await expect(correct).toContainText('Too few rated answers')
  await expect(correct).toContainText('Simulated')
})

test('an override is shown beside the result and does not move the gate', async ({ page }) => {
  await haveSession(page, demo.key)
  await page.goto(`${p}/runs/${demo.runs.good}`)
  const gate = page.getByRole('region', { name: 'Release gate' })
  const check = async () => {
    await gate.getByRole('button', { name: /^Check (again|the gate)$/ }).click()
    const dialog = page.getByRole('dialog')
    await dialog.getByLabel('Policy').selectOption({ label: 'support-release v1' })
    await dialog.getByLabel('Baseline').selectOption(demo.runs.fixed)
    const done = page.waitForResponse((r) => r.request().method() === 'POST' && r.url().includes('gate'))
    await dialog.getByRole('button', { name: 'Check the gate' }).click()
    const { passed, checks } = await (await done).json()
    await expect(dialog).toHaveCount(0)
    return { passed, checks }
  }
  const before = await check()
  expect(before.passed).toBe(true)
  // S015 is critical: if overrides counted, calling it failed would block the release.
  const { items } = await (await page.request.get(`/runs/${demo.runs.good}/cases?limit=100`)).json()
  await page.goto(`${p}/runs/${demo.runs.good}/cases/${items.find((c: { case_id: string }) => c.case_id === 'S015').run_case_id}`)
  await page.getByRole('button', { name: 'Override Correctness' }).click()
  const dialog = page.getByRole('dialog', { name: 'Override Correctness' })
  await dialog.getByLabel('Reason').fill('Made up for this test')
  await dialog.getByLabel('Your name').fill('Test person')
  await dialog.getByRole('button', { name: 'Save override' }).click()
  await expect(dialog).toHaveCount(0)
  const row = page.getByRole('row', { name: /^Correctness/ })
  await expect(row).toContainText('Passed') // the original stays
  await expect(row).toContainText('Overridden by Test person')
  await page.goto(`${p}/runs/${demo.runs.good}`)
  expect(await check()).toEqual(before)
})
