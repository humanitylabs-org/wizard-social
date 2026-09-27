import {createApp,hash} from '../server.mjs';
import {randomUUID} from 'node:crypto';
const app=createApp({dataDir:process.env.DATA_DIR||'/home/telos/.local/share/wizard-social',origin:process.env.PUBLIC_ORIGIN||'https://social.wizard001.com'});
let receipt=app.db.prepare("SELECT value FROM meta WHERE key='bootstrap'").get();
if(!receipt){
 app.db.exec('BEGIN IMMEDIATE');
 try{
  const owner=app.invite('James','owner');
  const members=['Novaire','Robert','Miguel'].map(label=>{const invite=app.invite(label);app.db.prepare('INSERT INTO commands VALUES(?,?,?,?,?)').run(randomUUID(),'bootstrap-owner',label,JSON.stringify(invite),invite.expires);return invite});
  const value=JSON.stringify({owner,members});app.db.prepare("INSERT INTO meta(key,value) VALUES('bootstrap',?)").run(value);app.db.exec('COMMIT');receipt={value};
 }catch(e){app.db.exec('ROLLBACK');throw e}
}
const data=JSON.parse(receipt.value);
const row=app.db.prepare('SELECT role,used_by,expires FROM invites WHERE hash=?').get(hash(data.owner.token));
console.log(JSON.stringify({ownerUrl:data.owner.url,ownerPending:row?.used_by===null,preparedFor:data.members.map(x=>x.label),members:app.db.prepare('SELECT count(*) AS n FROM members').get().n,events:app.db.prepare('SELECT count(*) AS n FROM events').get().n}));
await app.close();
