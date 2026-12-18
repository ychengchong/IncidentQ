import { test, expect } from '@playwright/test'

test.use({ channel: process.env.BROWSER_CHANNEL || 'msedge' })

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
