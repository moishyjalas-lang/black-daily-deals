type Claims=Record<string,unknown>;
export async function scannerDoor(op:string,body:Record<string,unknown>,claims:Claims,
  url:string,headers:Record<string,string>,record:(p:Record<string,unknown>)=>Promise<unknown>) {
  const who={workflow:String(claims.workflow||''),run_id:String(claims.run_id||''),sha:String(claims.sha||'')};
  const reject=async(reason:string,status=400)=>{
    await record({op,refused:reason,...who});
    return Response.json({ok:false,error:reason},{status});
  };
  if(claims.workflow_ref!=='moishyjalas-lang/black-daily-deals/.github/workflows/coupon-bridge.yml@refs/heads/main')
    return await reject('Only the main coupon bridge may write scanner data',403);
  const rows=body.rows;
  const call=async(name:string,args:unknown)=>{
    const r=await fetch(url+'/rest/v1/rpc/'+name,{method:'POST',headers,body:JSON.stringify(args)});
    if(!r.ok) throw Error('Scanner database request failed: '+r.status);
    return await r.json();
  };
  try {
    if(op==='coupons.scanner') {
      if(!Array.isArray(rows)||rows.length>500) return await reject('Invalid scanner batch');
      const results=await call('ebf_scanner_apply',{p_rows:rows});
      for(const r of results) if(!r.accepted) await record({op,refused:String(r.reason),event_key:r.key,...who});
      await record({op,rows_in:rows.length,rows_written:results.filter((r:any)=>r.accepted).length,...who});
      return Response.json({ok:true,results});
    }
    if(body.action!=='cursor' && body.action!=='commit') return await reject('Invalid scanner report action');
    const result=await call('ebf_scanner_state',{p_action:body.action,p_data:body.data||{}});
    await record({op,rows_in:0,...who});
    return Response.json({ok:true,...result});
  } catch { return await reject('Scanner database unavailable',502); }
}
