import {createApp} from '../server.mjs';
const app=createApp();const [command,label,role]=process.argv.slice(2);
if(command==='invite')console.log(JSON.stringify(app.invite(label||'Friend',role==='owner'?'owner':'member')));
else if(command==='status')console.log(JSON.stringify({mode:app.mode,members:app.db.prepare('SELECT name,role,pubkey FROM members').all(),events:app.db.prepare('SELECT count(*) AS count FROM events WHERE deleted=0').get()}));
else throw Error('Usage: admin.mjs invite LABEL [owner] | status');
await app.close();
