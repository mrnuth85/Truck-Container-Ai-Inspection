// Push-only worker. Never cache inspection photos, API responses or session data.
self.addEventListener('push',event=>{
  const data=event.data?.json();
  if(!Number.isSafeInteger(data?.id) || data.id<1)return;
  event.waitUntil((async()=>{
    const tabs=await self.clients.matchAll({type:'window',includeUncontrolled:true});
    const foreground=tabs.some(tab=>tab.visibilityState==='visible');
    await self.registration.showNotification('New inspection · '+(data.source==='telegram'?'Telegram':'Web'),{
      body:data.ref+' · Open inspection report',
      tag:'sv-inspection-'+data.id,
      data:{id:data.id},
      icon:'/inspector.svg',
      silent:!data.sound || foreground
    });
  })());
});
self.addEventListener('notificationclick',event=>{
  event.notification.close();
  const id=event.notification.data?.id;
  if(!Number.isSafeInteger(id) || id<1)return;
  const url=new URL('/inspections/'+id,self.location.origin).href;
  event.waitUntil((async()=>{
    const tabs=await self.clients.matchAll({type:'window',includeUncontrolled:true});
    const report=tabs.find(tab=>tab.url===url);
    if(report)return report.focus();
    return self.clients.openWindow(url);
  })());
});
