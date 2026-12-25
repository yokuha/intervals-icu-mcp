const fs=require('fs')
const j=JSON.parse(fs.readFileSync(process.argv[3]))
const time=j.data.streams.time, hrv=j.data.streams.hrv
const code=fs.readFileSync(process.argv[2],'utf8')
const icu={streams:{get:k=>k=='time'?{data:time}:k=='hrv'?{data:hrv}:null}}
const data=new Array(time.length).fill(null)
const f=new Function('icu','data',code)
const t0=process.hrtime.bigint(); f(icu,data); const ms=Number(process.hrtime.bigint()-t0)/1e6
fs.writeFileSync(process.argv[4],JSON.stringify(data))
const v=data.filter(x=>x!=null); console.log(process.argv[2], ms.toFixed(0)+' ms', 'n='+v.length)
