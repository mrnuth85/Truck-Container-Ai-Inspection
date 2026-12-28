export const pages = ['monitor','inspections','fleet-reports','telegram','ai-providers','performance','users','audit-log','trash'] as const;
export type PageName = typeof pages[number];
export const endpoints = {
  'ai-providers':'providers', performance:'metrics', users:'users', 'audit-log':'audit'
} as const;
export type AdminPage = keyof typeof endpoints;

export function readRoute(path:string, admin:boolean, editor:boolean) {
  const [base,child,account,...rest] = path.replace(/^\/+|\/+$/g,'').split('/');
  const page = pages.find(p=>p===base);
  const home = {page:'inspections' as PageName, id:0, trashId:0, telegram:'', create:false};
  if(!page || rest.length || (!admin && page!=='inspections' && page!=='fleet-reports'))return home;
  if(!child)return {...home,page};
  if(page==='trash' && !account && /^[1-9]\d{0,11}$/.test(child))return {...home,page,trashId:Number(child)};
  if(page==='inspections' && !account) {
    if(child==='new' && editor)return {...home,create:true};
    if(/^[1-9]\d{0,11}$/.test(child))return {...home,id:Number(child)};
  }
  if(page==='telegram' && child==='accounts' && /^\d{1,20}$/.test(account))return {...home,page,telegram:account};
  return home;
}

export function routePath(route:ReturnType<typeof readRoute>) {
  const suffix=route.trashId?'/'+route.trashId:route.telegram?'/accounts/'+route.telegram:route.id?'/'+route.id:route.create?'/new':'';
  return '/'+route.page+suffix;
}
