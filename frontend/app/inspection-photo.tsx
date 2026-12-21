import {useCallback, useEffect, useRef, useState} from 'react';
import {ChevronLeft, ChevronRight, Focus, ImageOff, Maximize2, Minimize2, Scan, Image as PhotoIcon, X} from 'lucide-react';
import ZoomPhoto, {type Target} from './zoom-photo';
import {View} from './photo-geometry';
import {damageSwipe} from './damage-swipe';
import {Row, api} from './api';

export default function InspectionPhoto({item, km}:{item:Row; km:boolean}) {
  const ids: string[] = item.photo_ids || [];
  const [index, setIndex] = useState(0);
  const [failed, setFailed] = useState(false);
  const [visible, setVisible] = useState(false);

  const dialog = useRef<HTMLDialogElement>(null);
  const frame = useRef<HTMLDivElement>(null);
  const [fullscreen,setFullscreen] = useState(false);
  useEffect(()=>{
    if(!visible)return;
    dialog.current?.showModal();
    const sync=()=>setFullscreen(document.fullscreenElement===frame.current);
    document.addEventListener('fullscreenchange',sync);
    return ()=>document.removeEventListener('fullscreenchange',sync);
  },[visible]);
  useEffect(()=>{
    if(!fullscreen)return;
    // Capture before zoom panning and album navigation, even when a button loses focus.
    function shortcut(e:KeyboardEvent) {
      if(e.altKey || e.ctrlKey || e.metaKey || e.shiftKey || e.isComposing)return;
      if(!['ArrowLeft','ArrowRight','Escape'].includes(e.key))return;
      e.preventDefault();
      e.stopPropagation();
      frame.current?.querySelector<HTMLButtonElement>(`button[aria-keyshortcuts="${e.key}"]`)?.click();
    }
    document.addEventListener('keydown',shortcut,true);
    return ()=>document.removeEventListener('keydown',shortcut,true);
  },[fullscreen]);
  async function toggleFullscreen() {
    const el=frame.current;
    if(!el)return;
    if(document.fullscreenElement===el) {
      await document.exitFullscreen();
    } else if(fullscreen) {
      setFullscreen(false);
    } else {
      // Use the entire viewport even when embedded browsers deny native fullscreen.
      setFullscreen(true);
      if(document.fullscreenEnabled && !document.fullscreenElement)
        await el.requestFullscreen().catch(()=>{});
    }
  }
  const expandLabel=fullscreen ? (km?'ចាកចេញពីអេក្រង់ពេញ':'Exit fullscreen') : (km?'ពេញអេក្រង់':'Fullscreen');
  function show(n:number) {
    if(n>=0 && n<ids.length){setIndex(n)}
  }
  const title=(km?'មើលរូបថត ':'Preview photos for ')+item.ref;
  if(!ids.length)return <span className="thumb blank" title={km?'គ្មានរូបថត':'No photo'}><ImageOff size={18}/></span>;
  return <>
    <button className="thumb" aria-label={title} title={title} onClick={()=>{show(0);setVisible(true)}}>
      {failed?<ImageOff size={18}/>:<img loading="lazy" decoding="async" src={'/api/photos/'+ids[0]+'?thumbnail=true'} alt="" onError={()=>setFailed(true)}/>}
      {ids.length>1 && <span>+{ids.length-1}</span>}
    </button>
    {visible && <dialog className="photoPeek" data-expanded={fullscreen} ref={dialog} aria-label={title}
      onClose={()=>{setVisible(false);setFullscreen(false)}}
      onCancel={e=>{if(fullscreen){e.preventDefault();void toggleFullscreen()}}}
      onKeyDown={e=>{
        if(fullscreen)return;
        if(e.key==='ArrowRight')show(index+1);
        if(e.key==='ArrowLeft')show(index-1);
      }}>
      <div className="peekFrame" ref={frame}>
        <div className="spread">
          <div><strong>{item.ref}</strong><small dir="auto">{item.telegram_submitter?.name || (item.telegram_submitter?.username && '@'+item.telegram_submitter.username) || item.purpose}</small></div>
          <div className="row">
            {ids.length>1 && <>
              <button aria-label={km?'រូបមុន':'Previous photo'} disabled={!index} onClick={()=>show(index-1)}><ChevronLeft size={16}/></button>
              {index+1} / {ids.length}
              <button aria-label={km?'រូបបន្ទាប់':'Next photo'} disabled={index+1>=ids.length} onClick={()=>show(index+1)}><ChevronRight size={16}/></button>
            </>}
            <button className="expandPhoto" title={fullscreen?expandLabel+' (Esc)':expandLabel} aria-label={expandLabel} aria-keyshortcuts={fullscreen?'Escape':undefined} onClick={toggleFullscreen}>
              {fullscreen?<Minimize2 size={17}/>:<Maximize2 size={17}/>}<span>{expandLabel}</span>
            </button>
            <button aria-label={km?'បិទ':'Close preview'} onClick={()=>dialog.current?.close()}><X size={18}/></button>
          </div>
        </div>
        <PhotoView fullscreen={fullscreen} key={ids[index]+':'+item.status} pid={ids[index]} item={item} km={km}/>
      </div>
    </dialog>}
  </>;
}

export function DamageSteps({km,index,total,go,fullscreen}:{fullscreen:boolean;km:boolean;index:number;total:number;go:(index:number)=>void}) {
  if(!total)return null;
  return <div className="damageSteps" role="group" aria-label={km?'ពិនិត្យការខូចខាត':'Review damage'}>
    <button aria-label={km?'ចំណុចមុន':'Previous damage'} disabled={index<=0}
      aria-keyshortcuts={fullscreen?'ArrowLeft':undefined} title={fullscreen?(km?'ចំណុចមុន':'Previous damage')+' (←)':undefined} onClick={()=>go(index-1)}>
      <ChevronLeft size={16}/>{km?'មុន':'Previous'}
    </button>
    <span role="status">{index<0 ? (km?'ទាំងអស់':'All')+' ('+total+')' : (index+1)+' / '+total}</span>
    <button aria-label={km?'ចំណុចបន្ទាប់':'Next damage'} disabled={index>=total-1}
      aria-keyshortcuts={fullscreen?'ArrowRight':undefined} title={fullscreen?(km?'ចំណុចបន្ទាប់':'Next damage')+' (→)':undefined} onClick={()=>go(index+1)}>
      {km?'បន្ទាប់':'Next'}<ChevronRight size={16}/>
    </button>
  </div>;
}

// The annotated JPEG already contains every label. Draw the single highlight
// over the original so overlapping labels cannot cover the selected damage.
export function previewLayers(originalSrc:string, annotatedSrc:string, findings:Row[], selected:Row|undefined, original:boolean, showAll:boolean) {
  const targets=findings.filter((d):d is Target=>!!d.box);
  if(original || !targets.length || (selected && !selected.box))
    return {mode:'original',src:originalSrc,targets:[]};
  if(selected && !showAll)
    return {mode:'selected',src:originalSrc,targets:targets.filter(d=>d===selected)};
  return {mode:'all',src:annotatedSrc,targets};
}

export function bindComparison(doc:Document,win:Window,hold:(active:boolean)=>void,toggle:()=>void) {
  let held=false;
  function release() {
    if(!held)return;
    held=false;
    hold(false);
  }
  function keyup(e:KeyboardEvent) {
    if(e.key===' ')release();
  }
  function keydown(e:KeyboardEvent) {
    if(e.defaultPrevented || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey || e.isComposing)return;
    if(e.key!==' ' && e.key.toLowerCase()!=='c')return;
    const target=e.target as HTMLElement|null;
    if(target?.isContentEditable || target?.closest?.('input,textarea,select'))return;
    e.preventDefault();
    if(e.repeat || held)return;
    if(e.key===' ') {
      held=true;
      hold(true);
    } else toggle();
  }
  doc.addEventListener('keydown',keydown);
  doc.addEventListener('keyup',keyup,true);
  doc.addEventListener('visibilitychange',release);
  win.addEventListener('blur',release);
  return ()=>{
    doc.removeEventListener('keydown',keydown);
    doc.removeEventListener('keyup',keyup,true);
    doc.removeEventListener('visibilitychange',release);
    win.removeEventListener('blur',release);
    release();
  };
}

function PhotoView({pid,item,km,fullscreen}:{fullscreen:boolean;pid:string;item:Row;km:boolean}) {
  const path = `inspections/${item.id}/photos/${pid}/preview`;
  const [data,setData] = useState<Row>();
  const [showAll,setShowAll] = useState(false);
  const [spaceHeld,setSpaceHeld] = useState(false);
  const [touchHeld,setTouchHeld] = useState(false);
  const holding=spaceHeld || touchHeld;
  const [original,setOriginal] = useState(false);
  const [annotationError,setAnnotationError] = useState(false);
  const [selected,setSelected] = useState<Row>();
  const [view,setView] = useState<View|null>(null);
  const results=useRef<HTMLDivElement>(null);
  useEffect(()=>{
    const panel=results.current;
    if(!panel || !selected)return;
    const observer=new ResizeObserver(()=>revealFinding(selected));
    observer.observe(panel);
    return ()=>observer.disconnect();
  },[selected]);
  function revealFinding(d:Row) {
    const panel=results.current;
    const row=panel?.querySelector<HTMLElement>(`[data-finding="${d.number}"]`);
    if(panel && row) {
      const bounds=row.getBoundingClientRect();
      const margin=Math.max(8,(panel.clientHeight-bounds.height)/2);
      panel.scrollTop+=bounds.top-panel.getBoundingClientRect().top-margin;
    }
  }
  function selectFinding(d:Row) {
    setSelected(d);
    revealFinding(d);
  }
  function focusFinding(d?:Row) {
    setView(null);
    if(d) {
      setOriginal(false);
      selectFinding(d);
    } else {
      setSelected(undefined);
      setShowAll(false);
      if(results.current)results.current.scrollTop=0;
    }
  }
  const [missing,setMissing] = useState(false);
  useEffect(()=>{
    let active=true;
    api(path).then(result=>{if(active)setData(result)})
      .catch(()=>{if(active)setData({error:true})});
    return ()=>{active=false};
  },[path]);
  const findings:Row[] = data?.findings || [];
  const located = findings.some(d=>d.located);
  const {mode,src,targets}=previewLayers('/api/photos/'+pid,'/api/'+path+'?image=true',findings,selected,holding || original || annotationError,showAll);
  const marked=mode!=='original';
  const canCompare=!!selected?.box && !annotationError && !missing;
  const [swipe]=useState(damageSwipe);
  const suppressClick=useRef(false);
  const index=selected?findings.indexOf(selected):-1;
  const compareTouch=useCallback((active:boolean)=>{
    swipe.cancel();
    setTouchHeld(active);
    if(!active) {
      setShowAll(false);
      setOriginal(false);
    }
  },[swipe]);
  useEffect(()=>{
    if(!canCompare)return;
    return bindComparison(document,window,active=>{
      setSpaceHeld(active);
      if(!active) {
        setShowAll(false);
        setOriginal(false);
      }
    },()=>{
      setShowAll(false);
      setOriginal(!showAll && !original);
    });
  },[canCompare,original,showAll]);
  const allLabel=km?'ប្រអប់ទាំងអស់':'All boxes';
  const selectedLabel=km?'តែប្រអប់ដែលបានជ្រើស':'Selected only';
  const originalLabel = km?'រូបដើម':'Original';
  return <div className="peekBody"
    onPointerDownCapture={e=>{
      suppressClick.current=false;
      const area=(e.target as Element).closest('.peekResults,.damageSteps,.peekStage[data-fit="true"]');
      swipe.begin(e,e.pointerType==='touch' && e.isPrimary && !!area && !holding && findings.length>0);
    }}
    onPointerMoveCapture={e=>swipe.move(e)}
    onPointerCancelCapture={swipe.cancel}
    onLostPointerCaptureCapture={swipe.cancel}
    onPointerUpCapture={e=>{
      const direction=swipe.finish(e);
      if(!direction || holding)return;
      suppressClick.current=true;
      const next=findings[index+direction];
      if(next)focusFinding(next);
    }}
    onClickCapture={e=>{
      if(suppressClick.current && e.detail) {
        e.preventDefault();
        e.stopPropagation();
      }
    }}>
    <div className="peekViewer">
      {data && <div className="peekSwitch" role="group" aria-label={km?'បង្ហាញរូបភាព':'Image view'}>
        <button disabled={!located || annotationError} aria-pressed={mode==='all'} onClick={()=>{
          setOriginal(false);
          if(selected && !selected.box)focusFinding();
          else setShowAll(!!selected);
        }}><Scan size={16}/>{allLabel}</button>
        <button disabled={!selected?.box || annotationError} title={canCompare?selectedLabel+' (C)':undefined}
          aria-keyshortcuts={canCompare && mode!=='selected'?'c':undefined} aria-pressed={mode==='selected'}
          onClick={()=>{setOriginal(false);setShowAll(false)}}><Focus size={16}/>{selectedLabel}</button>
        <button title={canCompare?originalLabel+(km?' (C · ចុច Space ឱ្យជាប់)':' (C · Hold Space)'):undefined}
          aria-keyshortcuts={canCompare?(mode==='selected'?'c Space':'Space'):undefined} aria-pressed={!marked} onClick={()=>setOriginal(true)}><PhotoIcon size={16}/>{originalLabel}</button>
      </div>}
      {!data ? <span>{km?'កំពុងផ្ទុក…':'Loading…'}</span> :
        missing && mode!=='all' ? <span role="alert">{km?'មិនអាចបង្ហាញរូបថត':'Unable to display this photo.'}</span> :
        <ZoomPhoto onHold={canCompare?compareTouch:undefined} fullscreen={fullscreen} src={src} km={km} marked={marked} box={selected?.box}
          targets={targets} select={selectFinding}
          view={view} change={setView} reset={()=>focusFinding()} alt={item.ref+' · '+(mode==='selected'?selectedLabel:marked?allLabel:originalLabel)}
          onError={()=>mode==='all'?setAnnotationError(true):setMissing(true)}>
          <DamageSteps fullscreen={fullscreen} km={km} index={index} total={findings.length}
            go={i=>focusFinding(findings[i])}/>
        </ZoomPhoto>}
    </div>
    <div className="peekResults" ref={results} lang="km" aria-live="polite">
      <strong>{km?'លទ្ធផល AI':'AI results · លទ្ធផល AI'}</strong>
      {findings.length>1 && <small className="swipeHint">{km?'អូសឆ្វេង ឬស្តាំនៅទីនេះ ដើម្បីមើលចំណុចខូច':'Swipe here for the next or previous damage'}</small>}
      {annotationError && <p role="alert">មិនអាចបង្ហាញរូបមានសម្គាល់បានទេ។</p>}
      {!data ? null : data.error ? <p role="alert">មិនអាចផ្ទុកលទ្ធផលបានទេ។</p> :
        !data.analyzed ? <p>{data.failed?'ការវិភាគមិនបានសម្រេច។':'មិនទាន់មានលទ្ធផលវិភាគទេ។'}</p> :
        <>
          {data.urgent && <p className="peekWarning">សូមឱ្យជាងពិនិត្យជាបន្ទាន់។</p>}
          {data.review && <p>សូមពិនិត្យផ្ទាល់ និងថតបន្ថែម។</p>}
          {!data.findings.length && <p>មិនឃើញការខូចខាតច្បាស់ក្នុងរូបនេះ។</p>}
          {data.findings.map((d:Row)=><div className="peekFinding" key={d.number}>
            <button className="peekTarget" data-finding={d.number} disabled={!d.box || annotationError}
              aria-pressed={selected===d && (marked || holding || !d.box || annotationError)}
              onClick={()=>focusFinding(d)}>
              <b style={{backgroundColor:d.color}}>{d.number} · {d.level}</b>
              {!d.box ? <small>ទីតាំងមិនច្បាស់</small> : <Scan size={18} aria-hidden="true"/>}
              <strong>{d.label}</strong>
              {d.description && <span>{d.description}</span>}
              {d.action && <span className="peekAdvice">→ {d.action}</span>}
            </button>
            {!!d.original.length && <details><summary>{km?'អត្ថបទដើម':'Original notes'}</summary>
              {d.original.map((text:string)=><p key={text} lang="en">{text}</p>)}
            </details>}
          </div>)}
        </>}
    </div>
  </div>;
}
