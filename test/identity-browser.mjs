import {chromium,expect} from '@playwright/test';
import {mkdtempSync,rmSync} from 'node:fs';
import {join} from 'node:path';
import {createApp} from '../server.mjs';

const scratch=process.env.TMPDIR||'/home/telos/.hermes/cache/scratch';
const dataDir=mkdtempSync(join(scratch,'social-identity-browser-'));
const app=createApp({dataDir,origin:'http://127.0.0.1:9183',port:9183});
await app.listen();
const invite=app.invite('Identity browser test','owner');
const browser=await chromium.launch({headless:true,args:['--no-sandbox']});
try{
 const context=await browser.newContext({viewport:{width:390,height:844}}),page=await context.newPage();
 await page.goto(app.origin+'/#invite='+encodeURIComponent(invite.token)+'&network='+encodeURIComponent(app.origin));
 await expect(page.getByRole('button',{name:/Create a protected local identity/})).toBeVisible();
 await page.getByRole('button',{name:/Create a protected local identity/}).click();
 await page.locator('#identity-passphrase').fill('browser test passphrase');
 await page.locator('#identity-passphrase-confirm').fill('browser test passphrase');
 await page.getByRole('button',{name:'Create encrypted identity'}).click();
 await page.locator('#join-name').fill('Identity browser test');
 await page.getByRole('button',{name:'Join with this identity'}).click();
 await expect(page.locator('#connection')).toHaveText('Members only',{timeout:30000});
 const stored=await page.evaluate(()=>JSON.parse(localStorage.getItem('ws:identity')));
 expect(stored.type).toBe('local');expect(stored.ncryptsec.startsWith('ncryptsec1')).toBeTruthy();expect(stored.secret).toBeUndefined();
 await page.reload();
 await expect(page.getByRole('button',{name:'Unlock identity'})).toBeVisible();
 await page.getByRole('button',{name:'Unlock identity'}).click();
 await page.locator('#unlock-passphrase').fill('browser test passphrase');
 await page.getByRole('button',{name:'Unlock',exact:true}).click();
 await expect(page.locator('#connection')).toHaveText('Members only',{timeout:30000});
 await context.close();
 console.log('PASS encrypted browser identity creation, no plaintext storage, reload lock, unlock');
}finally{await browser.close();await app.close();rmSync(dataDir,{recursive:true,force:true});}
