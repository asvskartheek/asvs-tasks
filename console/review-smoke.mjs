import {chromium} from "playwright"
import assert from "node:assert/strict"
const origin=process.env.CONSOLE_URL||"http://127.0.0.1:4817"
const b=await chromium.launch({channel:"chrome"}),p=await b.newPage()
p.setDefaultTimeout(6000)
const sent=[],errors=[]
p.on("pageerror",e=>errors.push(e.message))
// No delivery during browser testing.
await p.route("**/feedback",r=>{sent.push(r.request().postDataJSON());return r.fulfill({json:{status:"Simulated"}})})
try{
let videos=0
for(const card of (await (await p.request.get(origin+"/messages")).json()).slice(2,3).map(m=>JSON.parse(m.updateDataModel.value.payload).board.cards).flat()){
 const payload=JSON.parse((await (await p.request.get(origin+"/messages?task="+card.id)).json())[2].updateDataModel.value.payload)
 if(!payload.inbox?.media)continue
 await p.goto(origin+"/live#task="+card.id,{waitUntil:"domcontentloaded"})
 await p.waitForSelector('.portfolio a[href="#task='+card.id+'"][aria-current]')
 await p.waitForSelector(".pinTime:enabled")
 const slider=p.getByLabel("Video second")
 await slider.press("Home")
 await slider.press("ArrowRight")
 await p.getByLabel("Forward one second").click()
 await p.locator(".pinTime").click()
 assert.equal(await p.locator(".compose form header b").innerText(),"At 0:02")
 await p.getByLabel("Task feedback").fill("Isolated timeline test")
 await p.reload({waitUntil:"domcontentloaded"})
 assert.equal(await p.locator(".compose form header b").innerText(),"At 0:02")
 await p.locator(".compose button[type=submit]").click()
 await p.getByText("Simulated",{exact:true}).waitFor()
 assert.equal(sent.at(-1).at,2)
 assert.equal(sent.at(-1).task,card.id)
 assert.equal(sent.at(-1).token,payload.inbox.token)
 videos++
}
assert(videos>0)
console.log(videos,"live videos, seek, pin, reload and simulated send passed")
assert.deepEqual(errors,[])
}finally{await b.close()}
