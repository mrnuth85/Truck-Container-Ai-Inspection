import { useEffect, useState, useRef } from 'react';
import { QRCodeSVG } from 'qrcode.react';
import { Bot, ExternalLink, Users, RefreshCw, Images, Plug } from 'lucide-react';
import { api, date, label, Row } from './api';

export default function Telegram({km,navigate}:{km:boolean,navigate:(path:string)=>void}) {
  const tr = (en:string, kh:string) => km ? kh : en;
  const [info,setInfo] = useState<Row>();
  const [token,setToken] = useState('');
  function gallery(person:Row){
    navigate('/telegram/accounts/'+person.telegram);
  }
  const [search,setSearch] = useState('');
  const [page,setPage] = useState(1);
  const [message,setMessage] = useState('');
  const [error,setError] = useState('');
  const [busy,setBusy] = useState(false);
  const [offline,setOffline] = useState(false);
  const version = useRef(0);
  async function refresh(){
    const request = ++version.current;
    try {
      const data = await api('telegram?'+new URLSearchParams({page:String(page),search}));
      if(request===version.current){setInfo(data);setOffline(false)}
    } catch {
      if(request===version.current)setOffline(true);
    }
  }
  useEffect(()=>{
    const initial=window.setTimeout(refresh,200);
    const timer = window.setInterval(()=>{if(!document.hidden)refresh()},8000);
    return ()=>{clearTimeout(initial);clearInterval(timer);version.current++};
  },[search,page]);
  async function run(fn:()=>Promise<string>){
    setError('');setMessage('');setBusy(true);
    try {setMessage(await fn());await refresh()}
    catch(e){setError((e as Error).message)}
    finally{setBusy(false)}
  }
  if(!info)return offline ? <button onClick={refresh}>Retry loading Telegram settings</button> : <p>Loading…</p>;
  const webhook = info.state==='webhook';
  const url = info.username && 'https://t.me/'+info.username;
  const states:Record<string,string> = {
    disabled:tr('Disabled','បានបិទ'), connected:tr('Connected','បានភ្ជាប់'),
    waiting:'Waiting for polling service', conflict:'Another instance is polling this bot',
    retrying:'Telegram rate limit · retrying', unauthorized:'Token rejected',
    unavailable:'Telegram unavailable', delivery_error:'Update processing failed', webhook:'Webhook · managed in .env'
  };
  function save(enabled:boolean){
    run(async()=>{
      await api('telegram',{enabled,token:enabled ? token.trim() : ''});
      setToken('');
      return enabled ? tr('Settings saved.','បានរក្សាទុក។') : tr('Bot disabled. Saved token retained.','បានបិទបូត។');
    });
  }
  const feedback = error ? <p className="error" role="alert">{error}</p> :
    <div role="status">{busy ? tr('Working…','សូមរង់ចាំ…') : message}</div>;
  return <div className="tg">
    {offline && <div role="alert" className="error">Refresh failed. Status may be out of date.</div>}
    <div className="tgCards">
      <section className="panel">
        <div className="spread"><h2><Bot size={21}/>{tr('Connection','ការតភ្ជាប់')}</h2>
          <span className={'tgState '+info.state}>{offline?'Offline':states[info.state]}</span></div>
        {webhook ? <p>Webhook credentials are managed by the server.</p> : <>
          <p>{tr('Create a dedicated bot with','បង្កើតបូតជាមួយ')} <a target="_blank" rel="noreferrer" href="https://t.me/BotFather">@BotFather <ExternalLink size={13}/></a> {tr('using /newbot.','ដោយប្រើ /newbot។')}</p>
          <label>{tr('Bot token','ថូខឹនបូត')}
            <input type="password" autoComplete="new-password" value={token} maxLength={150}
              disabled={busy} onChange={e=>{setToken(e.target.value);setMessage('');setError('')}}
              placeholder={info.configured?'Saved · enter a new token to replace':tr('Paste token from BotFather','បញ្ចូលថូខឹនពី BotFather')}/>
          </label>
          <small>{tr('Testing checks the bot identity without saving or sending a message.','សាកល្បងដោយមិនរក្សាទុក ឬផ្ញើសារ។')}</small>
          <div className="row">
            <button disabled={busy} onClick={()=>run(async()=>{
              const result=await api('telegram/test',{token:token.trim()});
              return '@'+result.username+' · '+tr('Token verified. No settings changed.','ថូខឹនត្រឹមត្រូវ។')
            })}><Plug size={16}/>{tr('Test connection','សាកល្បងការតភ្ជាប់')}</button>
            {(!info.enabled || token.trim()) && <button className="primary" disabled={busy || (!token.trim()&&!info.configured)} onClick={()=>save(true)}>{tr('Save and enable','រក្សាទុក និងបើក')}</button>}
            {info.enabled && <button disabled={busy} onClick={()=>save(false)}>{tr('Disable bot','បិទបូត')}</button>}
          </div>
        </>}
        {feedback}
        {url && <div className="tgQr"><QRCodeSVG value={url} size={106} marginSize={4}/><div><a target="_blank" rel="noreferrer" href={url}>@{info.username} <ExternalLink size={14}/></a><small>{tr('Scan to open a private chat','ស្កេនដើម្បីបើកការជជែកឯកជន')}</small></div></div>}
      </section>
      <section className="panel">
        <h2><Users size={20}/>{tr('Open to everyone','បើកសម្រាប់អ្នកគ្រប់គ្នា')}</h2>
        <p>{tr('Anyone can send a photo in a private chat. No account setup or approval is required.','អ្នកគ្រប់គ្នាអាចផ្ញើរូបថតក្នុងការជជែកឯកជន ដោយមិនចាំបាច់ចុះឈ្មោះ។')}</p>
        <p>{tr('Send /inspect for guided uploads or /history to check your own inspections.','ផ្ញើ /inspect ដើម្បីទទួលការណែនាំ ឬ /history ដើម្បីមើលប្រវត្តិរបស់អ្នក។')}</p>
        <small>{tr('The first message records the sender’s Telegram ID. Names and usernames update automatically. Bot users have no dashboard access.','ប្រព័ន្ធរក្សាទុកលេខសម្គាល់ Telegram ហើយធ្វើបច្ចុប្បន្នភាពឈ្មោះដោយស្វ័យប្រវត្តិ។')}</small>
      </section>
    </div>
    <section className="panel">
      <div className="spread"><h2><Users size={19}/>{tr('Telegram accounts','គណនី Telegram')} · {info.count}</h2>
        <input type="search" aria-label="Search Telegram accounts" maxLength={100} placeholder={tr('Name, @username or ID','ឈ្មោះ ឬលេខសម្គាល់')} value={search} onChange={e=>{setSearch(e.target.value);setPage(1)}}/>
      </div>
      {!info.accounts.length ? <p>{search?'No matching accounts.':'Accounts appear here after their first private message.'}</p> :
        <div className="scroll"><table><thead><tr>{['Name','Username','Telegram ID','First seen','Last seen','Inspections'].map(x=><th key={x}>{x}</th>)}</tr></thead>
        <tbody>{info.accounts.map((a:Row)=><tr className="tgPerson" key={a.telegram} onClick={()=>gallery(a)}><td><button className="link" aria-label={'View photos for '+a.telegram}><bdi>{a.name || (a.username?'@'+a.username:tr('View photos','មើលរូបថត'))}</bdi> →</button></td><td>{a.username?'@'+a.username:'—'}</td><td>{a.telegram}</td><td>{a.first_seen?date(a.first_seen):'—'}</td><td>{a.last_seen?date(a.last_seen):'—'}</td><td>{a.inspections}</td></tr>)}</tbody></table></div>}
      {(info.count>10 || page>1) && <div className="row"><button disabled={page===1} onClick={()=>setPage(page-1)}>Previous</button>{page}<button disabled={page*10>=info.count} onClick={()=>setPage(page+1)}>Next</button></div>}
    </section>
    {!info.ready && <div className="warning row">{tr('Photo analysis requires an enabled vision provider.','ការវិភាគរូបថតត្រូវការអ្នកផ្តល់ AI។')}<button onClick={()=>navigate('/ai-providers')}>AI providers →</button></div>}
    <section className="panel">
      <div className="spread"><h2><Images size={19}/>{tr('Recent uploads','រូបថតថ្មីៗ')}</h2><button onClick={refresh}><RefreshCw size={15}/>{tr('Refresh','ធ្វើបច្ចុប្បន្នភាព')}</button></div>
      {!info.uploads.length ? <p>{tr('No Telegram uploads yet. Send /inspect to the bot, enter a purpose and mode, then send a photo or album.','មិនទាន់មានរូបថតទេ។ ផ្ញើ /inspect រួចធ្វើតាមការណែនាំ។')}</p> :
        <div className="scroll"><table><thead><tr>{['Inspection','User','Photos','Received','Status'].map(x=><th key={x}>{x}</th>)}</tr></thead>
          <tbody>{info.uploads.map((i:Row)=><tr key={i.id}><td><button onClick={()=>navigate('/inspections/'+i.id)}>{i.ref}</button></td><td><button className="link" onClick={()=>gallery(i)}>{i.username?'@'+i.username:i.name || 'Telegram'}</button><small>{i.telegram}</small></td><td>{i.photos}</td><td>{date(i.created)}</td><td>{label(i.status)}</td></tr>)}</tbody>
        </table></div>}
    </section>
  </div>
}
