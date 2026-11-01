import subprocess,json,ipaddress,os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC,datetime
from platform_core.cloud_bootstrap import ROOT
base=ROOT/'.local/accounts/idp-new'
urls=['https://checkip.amazonaws.com','https://api.ipify.org','https://ifconfig.me/ip']
def fetch(url):
 p=subprocess.run(['curl','-4','--noproxy','*','--fail','--silent','--show-error','--max-time','10',url],capture_output=True,timeout=12)
 row={'source':url,'exit':p.returncode,'stderr':p.stderr.decode(errors='replace')[:250]}
 if p.returncode==0:
  try:
   ip=ipaddress.ip_address(p.stdout.decode().strip());assert ip.version==4 and ip.is_global
   row['address']=str(ip)
  except Exception:row['invalid_response']=True
 return row
with ThreadPoolExecutor(max_workers=3) as pool:rows=list(pool.map(fetch,urls))
values=[r['address'] for r in rows if r.get('address')];agrees=len(values)>=2 and len(set(values))==1
report={'observed_at':datetime.now(UTC).isoformat(),'results':rows,'single_address_agrees':agrees}
p=base/'operator-route-check.json';fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
with os.fdopen(fd,'w') as h:json.dump(report,h,indent=2)
if agrees:
 p=base/'operator-address.json';fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
 with os.fdopen(fd,'w') as h:json.dump({'observed_at':report['observed_at'],'addresses':values,'sources':[r['source'] for r in rows if r.get('address')],'single_address_agrees':True},h,indent=2)
print(json.dumps({'address_sources':[{'source':r['source'],'exit':r['exit'],'valid_address':bool(r.get('address')),'error':r.get('stderr')} for r in rows],'single_address_agrees':agrees}))
