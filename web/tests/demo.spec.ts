import { test, expect } from '@playwright/test'

test.use({ channel: process.env.BROWSER_CHANNEL || (process.platform==='win32'?'msedge':'chromium'), offline:true })

for (const [fault, count] of [['Image blur',22],['Threshold change',23],['Inference timeout',25]] as const) {
  test('standalone '+fault, async ({page}) => {
    const requests:string[]=[]
    page.on('request',r=>{if(r.url().startsWith('http'))requests.push(r.url())})
    await page.goto(new URL('../../demo/index.html',import.meta.url).href)
    const click=(name:string)=>page.getByRole('button',{name}).click()
    for(const width of [1280,390]){
      await page.setViewportSize({width,height:844})
      await expect(page.getByText('Healthy',{exact:true})).toBeVisible()
      await click(fault)
      await expect(page.getByText(count+' of 420 inspections flagged')).toBeVisible()
      await click('Investigate alert')
      await expect(page.getByText('Approval required')).toBeVisible()
      await expect(page.getByAltText('Observed component')).toHaveJSProperty('complete',true)
      if(fault==='Threshold change')await expect(page.getByText(/LangGraph escalated/)).toBeVisible()
      await click('Reject')
      await expect(page.getByText('Proposal declined')).toBeVisible()
      await click('Reset shift')
      await click(fault)
      await click('Investigate alert')
      await click('Approve and verify')
      await expect(page.getByText('Recovery verified')).toBeVisible()
      await expect(page.locator('tbody tr')).toHaveCount(3)
      expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true)
      await click('Try another fault')
    }
    expect(requests).toEqual([])
  })
}
