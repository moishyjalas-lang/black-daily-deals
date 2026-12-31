// Re-read the live price and coupon immediately before a send.
export async function freshScannerDeal<T extends {store:string;external_id:string;price:unknown}>(
  read:(path:string)=>Promise<Response>, old:T, maxPrice?:unknown):Promise<T|null> {
  const q=new URLSearchParams({select:'*',store:'eq.'+old.store,external_id:'eq.'+old.external_id,limit:'1'});
  const r=await read('deals_live?'+q);
  if(!r.ok) throw Error('Live deal re-check failed');
  const [row]=await r.json();
  const price=Number(row?.price), cap=maxPrice==null?Infinity:Number(maxPrice);
  if(!row || !Number.isFinite(price) || price<=0 || price>cap || price>Number(old.price)) return null;
  return row as T;
}

// Refresh only coupon-bearing picks. Preserve the identity of each retired pick.
export async function refreshWatcherPicks<P extends {id:number},D extends {store:string;external_id:string;price:unknown;coupon_label?:string|null}>(
  picks:{p:P;d:D}[], read:(path:string)=>Promise<Response>, maxPrice?:unknown) {
  const refreshed=await Promise.all(picks.map(async x=>({p:x.p,
    d:x.d.coupon_label ? await freshScannerDeal(read,x.d,maxPrice) : x.d})));
  return {picks:refreshed.filter((x):x is {p:P;d:D}=>!!x.d),
    expired:refreshed.filter(x=>!x.d).map(x=>x.p.id)};
}
