import { test, expect } from '@playwright/test'

test.use({ channel: process.env.BROWSER_CHANNEL || (process.platform === 'win32' ? 'msedge' : 'chromium') })

test('operator review with isolated decisions', async ({ page }) => {
  await page.route('**/v1/incidents/*/recovery', (r) =>
    r.fulfill({ json: { event: 'available' } }),
  )
  await page.route('**/v1/incidents/*/proposals', (r) =>
    r.fulfill({
      json: {
        event: 'pending',
        version: 1,
        action_id: 'fixture',
        proposal_hash: 'bound',
        body: {
          report: {
            snapshot_hash: r.request().postDataJSON().snapshot_hash,
            proposed_action: 'request_new_captures',
          },
          parameters: { capture: 'paired_reference' },
          expires: new Date(Date.now() + 300000).toISOString(),
        },
      },
    }),
  )
  await page.route('**/v1/incidents/*/reviews', async (r) => {
    expect(r.request().postDataJSON()).toEqual({
      action_id: 'fixture',
      state_version: 1,
      proposal_hash: 'bound',
      decision: 'approve',
    })
    const windows = Array.from({ length: 3 }, () => ({
      requests: 20,
      reviews: 0,
      timeouts: 0,
      healthy: true,
    }))
    await r.fulfill({
      json: {
        event: 'resolved',
        body: {
          treated: windows,
          control: windows.map((w) => ({ ...w, reviews: 5 })),
          wait_seconds: 4,
        },
      },
    })
  })
  await page.goto('http://127.0.0.1:8061/')
  await page.getByRole('button', { name: 'Investigation report' }).click()
  await expect(page.getByText('Open review')).toBeDisabled()
  await page.getByLabel('Operator key').fill('fixture')
  await page.getByText('Open review').click()
  await expect(page.getByText(/capture = paired_reference/)).toBeVisible()
  await page.getByText('Approve and verify').click()
  await expect(page.getByText('Recovery verified')).toBeVisible()
  await expect(page.getByLabel('Operator key')).toHaveCount(0)
  await expect(
    page.getByLabel('Sandbox recovery').locator('tbody tr'),
  ).toHaveCount(3)
})

for (const offline of [false, true]) {
  test(
    offline ? 'offline mobile replay' : 'SQL desktop replay',
    async ({ page }, info) => {
      const errors: string[] = []
      page.on('pageerror', (e) => errors.push(e.message))
      if (offline) {
        await page.setViewportSize({ width: 390, height: 844 })
        await page.route('**/v1/**', (r) => r.abort())
      }
      await page.goto('http://127.0.0.1:8061/' + (offline ? 'replay' : ''))
      await expect(page.getByText('Image blur likely')).toBeVisible()
      await expect(page.locator('tbody tr')).toHaveCount(20)
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
      ).toBe(true)
      await page.screenshot({ path: info.outputPath('shift.png') })
      await page.getByRole('button', { name: 'Investigation report' }).click()
      await expect(page.getByRole('dialog')).toContainText('Awaiting approval')
      if (offline) {
        await expect(page.getByLabel('Operator key')).toHaveCount(0)
        await expect(page.getByLabel('Sandbox recovery')).toHaveCount(0)
      }
      await page.getByText('Image samples', { exact: true }).click()
      await expect(
        page.getByRole('dialog').getByAltText('Reference crop').first(),
      ).toBeVisible()
      await page.screenshot({ path: info.outputPath('report.png') })
      await page.keyboard.press('Escape')
      await page.getByRole('button', { name: 'View evidence' }).click()
      await expect(page.getByRole('dialog')).toBeVisible()
      await expect(page.getByAltText('Observed crop')).toBeVisible()
      await page.keyboard.press('Escape')
      await page.getByLabel('Filter route').selectOption('review')
      await expect(page.locator('tbody tr')).toHaveCount(6)
      await page.getByRole('button', { name: 'Window 00:00' }).click()
      await expect(page.getByText('Normal operation')).toBeVisible()
      await expect(page.locator('tbody tr')).toHaveCount(0)
      await page.getByRole('button', { name: 'Threshold change' }).click()
      await expect(page.getByText('Threshold increased')).toBeVisible()
      await page
        .getByRole('button', { name: 'Timeout', exact: true })
        .first()
        .click()
      await expect(page.getByText('Inference timeout')).toBeVisible()
      await page.getByRole('button', { name: 'View evidence' }).click()
      await expect(page.getByRole('dialog')).toContainText('Unavailable')
      await expect(page.getByRole('dialog')).toContainText('150.00 ms')
      await page.keyboard.press('Escape')
      await page.getByLabel('Timeline metric').selectOption('depth')
      await page.getByRole('button', { name: 'Clean', exact: true }).click()
      await expect(page.getByText('Normal operation')).toBeVisible()
      await page.getByRole('button', { name: 'Next window' }).click()
      await expect(
        page.getByRole('button', { name: 'Window 00:10' }),
      ).toHaveAttribute('aria-pressed', 'true')
      await page.locator('tbody button').first().click()
      await expect(page.getByRole('dialog')).toContainText('Active cutoff')
      expect(errors).toEqual([])
    },
  )
}
