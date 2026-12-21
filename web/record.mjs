// Run from web/. Capture the actual offline workflow, without a server.
import { chromium } from '@playwright/test'
import { mkdir } from 'node:fs/promises'
const dir='../artifacts/recording'
await mkdir(dir,{recursive:true})
const browser=await chromium.launch({channel:process.env.BROWSER_CHANNEL || (process.platform==='win32'?'msedge':'chromium')})
const size={width:1280,height:840}
const quick=process.argv.includes('--preview')
const page=await browser.newPage({viewport:size,offline:true,recordVideo:quick?undefined:{dir,size}})
try {
  await page.goto(new URL('../demo/index.html',import.meta.url).href)
  const steps=['','Image blur','Investigate alert','Approve and verify','Try another fault','Threshold change','Investigate alert','Reject','Try another fault','Inference timeout','Investigate alert','Approve and verify']
  for(const [i,name] of steps.entries()){
    if(name)await page.getByRole('button',{name}).click()
    await page.screenshot({path:dir+'/step'+String(i).padStart(2,'0')+'.png'})
    if(!quick)await page.waitForTimeout([5000,6000,8500,8000,2200,5000,8500,5000,2200,5000,8000,8000][i])
  }
  await page.close()
  if(!quick)await page.video().saveAs(dir+'/IncidentQ.webm')
} finally {await browser.close()}
