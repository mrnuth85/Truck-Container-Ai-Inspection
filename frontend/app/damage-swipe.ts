type Sample = Pick<PointerEvent,'pointerId'|'clientX'|'clientY'|'timeStamp'>;

// A gesture is eligible only at touch-down. A pinch that ends at Fit must
// never turn the remaining finger into a new swipe.
export function damageSwipe() {
  let start:Sample|undefined;
  function cancel() { start=undefined; }
  function move(p:Sample) {
    if(!start || start.pointerId!==p.pointerId)return;
    const dx=Math.abs(p.clientX-start.clientX),dy=Math.abs(p.clientY-start.clientY);
    if(dy>14 && dy>dx)cancel();
  }
  return {
    begin(p:Sample,eligible:boolean) {
      start=eligible?p:undefined;
    },
    move,
    cancel,
    finish(p:Sample) {
      if(!start || start.pointerId!==p.pointerId)return 0;
      const dx=p.clientX-start.clientX,dy=p.clientY-start.clientY;
      const elapsed=p.timeStamp-start.timeStamp;
      cancel();
      if(elapsed>650 || Math.abs(dx)<48 || Math.abs(dx)<1.8*Math.abs(dy))return 0;
      return dx<0?1:-1;
    }
  };
}
