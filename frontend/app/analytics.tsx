import {useEffect,useState} from 'react'
import {api,fields,label,Row,Run} from './api'

export default function Analytics({run}:{run:Run}){
 const [query,setQuery]=useState('')
 const [report,setReport]=useState<Row>()
 useEffect(()=>{
  let live=true
  run(async()=>{const data=await api('analytics?'+query);if(live)setReport(data)})
  return ()=>{live=false}
 },[query])
 return <>
 <form className="panel grid" onSubmit={event=>{
   event.preventDefault()
   const values=fields(event.currentTarget)
   setQuery(new URLSearchParams(Object.entries(values).filter(([,v])=>v)).toString())
 }}>
 <label>From<input type="date" name="start"/></label>
 <label>Through<input type="date" name="end"/></label>
 <label>Department<input name="department"/></label>
 <button className="primary">Apply filters</button>
 </form>
 {report&&<>
 <div className="spread"><small>Phnom Penh dates · Each observation belongs to one photograph. Multiple photos can show the same damage.</small>
 <div className="row">{['xlsx','csv'].map(f=><a key={f} href={'/api/analytics?'+query+'&format='+f}>{f.toUpperCase()}</a>)}<button onClick={()=>window.print()}>Print</button></div></div>
 <div className="stats">{[['Inspections',report.count],['Observations',report.observations],['Verified',report.verified],['Critical',report.stats.severity.CRITICAL??0]].map(([name,n])=><article key={name}><small>{name}</small><strong>{n}</strong></article>)}</div>
 <div className="chartGrid">{Object.keys(report.stats).map(group=>{
   const entries=Object.entries(report.stats[group]) as [string,number][]
   if(['daily','monthly'].includes(group))entries.sort(([a],[b])=>b.localeCompare(a))
   else entries.sort((a,b)=>b[1]-a[1])
   const max=entries.reduce((m,[,n])=>Math.max(n,m),1)
   return <article className="panel" key={group}><h2>{label(group)}</h2>
    {!entries.length&&<small>No records for these filters</small>}
    {entries.map(([key,n])=><div key={key}><div className="spread"><span>{key.replaceAll('_',' ')}</span><strong>{n.toLocaleString()}</strong></div><progress max={max} value={n}/></div>)}
   </article>
 })}</div>
 </>}
 </>
}
