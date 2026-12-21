import { useEffect, useRef, useState } from 'react';
import { ArrowLeft, ChevronLeft, ChevronRight, ExternalLink, RefreshCw, X } from 'lucide-react';
import { api, busy, date, label, Row } from './api';
import { Evidence } from './report';

function resultText(photo: Row) {
  if (!photo.result) return photo.error || (busy.includes(photo.status) ? 'Analyzing…' : 'No result available');
  const findings: Row[] = photo.result.damages;
  if (!findings.length) return 'No damage reported';
  const order = ['UNKNOWN','MINOR','MODERATE','MAJOR','CRITICAL'];
  const highest = Math.max(...findings.map(d=>order.indexOf(d.severity)));
  return <><span className={'tag '+order[highest]}>{label(order[highest])}</span> {findings.length} {findings.length===1?'finding':'findings'}</>;
}

function PhotoViewer({photos,start,close}:{photos:Row[];start:number;close:()=>void}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [index,setIndex] = useState(start);
  const photo = photos[index];
  useEffect(()=>{dialog.current?.showModal()},[]);
  useEffect(()=>{dialog.current?.scrollTo(0,0)},[index]);
  return <dialog ref={dialog} className="tgViewer" aria-label="Photo and inspection results" onClose={close}
    onKeyDown={e=>{
      if(e.key==='ArrowLeft' && index>0)setIndex(index-1);
      if(e.key==='ArrowRight' && index<photos.length-1)setIndex(index+1);
    }}>
    <div className="spread">
      <div className="row">
        <strong>{photo.ref}</strong>
        <span className={'tag '+photo.status}>{label(photo.status)}</span>
        <a href={'/inspections/'+photo.inspection} target="_blank" rel="noopener noreferrer">Full report <ExternalLink size={14}/></a>
      </div>
      <div className="row">
        <button aria-label="Previous photo" disabled={!index} onClick={()=>setIndex(index-1)}><ChevronLeft size={17}/></button>
        {index+1} / {photos.length}
        <button aria-label="Next photo" disabled={index===photos.length-1} onClick={()=>setIndex(index+1)}><ChevronRight size={17}/></button>
        <button aria-label="Close photo" onClick={()=>dialog.current?.close()}><X size={17}/></button>
      </div>
    </div>
    <p>{photo.purpose} · {date(photo.created)} · {photo.mode}</p>
    <Evidence key={photo.id} photo={photo}/>
  </dialog>
}

export default function TelegramGallery({telegram,km,back,backLabel}:{telegram:string;km:boolean;back:()=>void;backLabel?:string}) {
  const [page,setPage] = useState(1);
  const [revision,reload] = useState(0);
  const [data,setData] = useState<{account:Row;total:number; photos:Row[]}>();
  const [error,setError] = useState('');
  const [selected,select] = useState<number>();
  useEffect(()=>{
    let live=true;
    setError('');
    setData(undefined);
    api('telegram/accounts/'+encodeURIComponent(telegram)+'/photos?page='+page)
      .then(result=>{if(live)setData(result)})
      .catch(e=>{if(live)setError(e.message)});
    return ()=>{live=false};
  },[telegram,page,revision]);
  function changePage(n:number){
    setPage(n);
    window.scrollTo(0,0);
  }
  const account:Row=data?.account || {telegram};
  return <section className="tgGallery">
    <button className="back" onClick={back}><ArrowLeft size={16}/>{backLabel || (km?'គណនី Telegram':'Telegram accounts')}</button>
    <div className="spread">
      <div><h2 dir="auto">{account.name || (account.username?'@'+account.username:'Telegram '+account.telegram)}</h2>
        <small>{account.name && account.username && '@'+account.username+' · '}ID {account.telegram}{data && ' · '+data.total+' '+(data.total===1?'photo':'photos')}</small>
      </div>
      <button onClick={()=>reload(r=>r+1)}><RefreshCw size={15}/>{km?'ធ្វើបច្ចុប្បន្នភាព':'Refresh'}</button>
    </div>
    {error ? <p role="alert" className="error">{error}</p> : !data ? <p>Loading photos…</p> :
      !data.total ? <p className="panel">No photos uploaded by this account yet.</p> : <>
      <p>{km?'ចុចលើរូបថតដើម្បីមើលលទ្ធផល AI។':'Select a photo to review its AI findings and annotations.'}</p>
      <div className="tgPhotos">
        {data.photos.map((photo,i)=><button className="tgPhoto" key={photo.id} onClick={()=>select(i)}>
          <img loading="lazy" src={'/api/photos/'+photo.id+'?preview=true'} alt={'Photo '+(i+1)+' · '+photo.ref}/>
          <span className="spread"><strong>{photo.ref}</strong><span className={'tag '+photo.status}>{label(photo.status)}</span></span>
          <small>{date(photo.created)} · {photo.mode}</small>
          <span>{resultText(photo)}</span>
        </button>)}
      </div>
      {data.total>12 && <div className="row">
        <button disabled={page===1} onClick={()=>changePage(page-1)}>Previous</button>
        {page} / {Math.ceil(data.total/12)}
        <button disabled={page*12>=data.total} onClick={()=>changePage(page+1)}>Next</button>
      </div>}
      {selected!==undefined && <PhotoViewer photos={data.photos} start={selected} close={()=>select(undefined)}/>}
    </>}
  </section>
}
