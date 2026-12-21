const assert=require('node:assert/strict')
const events={},shown=[],opened=[]
global.self={location:{origin:'https://example.org'},addEventListener:(key,fn)=>events[key]=fn,
 registration:{showNotification:(title,options)=>shown.push({title,...options})},
 clients:{matchAll:async()=>[],openWindow:url=>opened.push(url)}}
require('./public/push.js')
async function check(){
 let pending
 const waitUntil=p=>pending=p
 for(const source of ['telegram','web']){
  events.push({waitUntil,data:{json:()=>({id:12,source,ref:'INS/26-000012',sound:true})}})
  await pending
 }
 assert.equal(shown.length,2)
 assert.match(shown[0].title,/Telegram/)
 assert.match(shown[1].title,/Web/)
 assert.equal(shown[0].silent,false)
 events.notificationclick({waitUntil,notification:{close(){},data:shown[0].data}})
 await pending
 assert.deepEqual(opened,['https://example.org/inspections/12'])
 self.clients.matchAll=async()=>[{visibilityState:'visible'}]
 events.push({waitUntil,data:{json:()=>({id:13,source:'web',sound:true})}})
 await pending
 assert.equal(shown[2].silent,true)
 console.log('Background push, foreground sound suppression and report navigation passed')
}
check().catch(e=>{console.error(e);process.exitCode=1})
