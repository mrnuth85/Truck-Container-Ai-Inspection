export type Box = [number,number,number,number];
export type View = {z:number,x:number,y:number};
export const fit:View = {z:1,x:0,y:0};
export const maxZoom = 8;
const clamp = (n:number,limit:number)=>Math.max(-limit,Math.min(n,limit));

// All translations are in screen pixels from the center of the fitted image.
export function geometry(w:number,h:number,ratio:number) {
  const width=Math.min(w,h*ratio), height=width/ratio;
  const zoom=(z:number)=>Math.max(1,Math.min(maxZoom,z));
  function bound({z,x,y}:View) {
    return {z,x:clamp(x,Math.max(0,(width*z-w)/2)),y:clamp(y,Math.max(0,(height*z-h)/2))};
  }
  function focus([left,top,bw,bh]:Box) {
    const z=zoom(.72*Math.min(w/(width*bw),h/(height*bh)));
    return bound({z,x:(.5-left-bw/2)*width*z,y:(.5-top-bh/2)*height*z});
  }
  function move(view:View,factor:number,px=0,py=0,dx=0,dy=0) {
    const z=zoom(view.z*factor);
    return bound({z,x:px+(view.x-px)*z/view.z+dx,y:py+(view.y-py)*z/view.z+dy});
  }
  return {width,height,bound,focus,move};
}

// Prefer the smallest enclosing box. Repeat clicks can reach covered boxes.
export function pickBox<T extends {box:Box}>(targets:T[],x:number,y:number,selected?:Box) {
  const hits=targets.filter(({box:[l,t,w,h]})=>x>=l && x<=l+w && y>=t && y<=t+h);
  hits.sort((a,b)=>a.box[2]*a.box[3]-b.box[2]*b.box[3]);
  if(!hits.length)return;
  return hits[(hits.findIndex(t=>t.box===selected)+1)%hits.length];
}
