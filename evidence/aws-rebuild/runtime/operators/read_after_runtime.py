"""Read shared foundation health after the disposable fixture is gone."""
import os,json,subprocess,hashlib
from pathlib import Path
from datetime import UTC,datetime
import boto3
from botocore.config import Config
from platform_core.cloud_bootstrap import ROOT
os.umask(0o077)
base=ROOT/'.local/accounts/idp-new';context=json.loads((base/'context.json').read_text());window=base/'runtime-check-window';result=json.loads((window/'result.json').read_text());assert result['success']
s=boto3.Session(profile_name='idp-new',region_name='us-east-1')
def call(service,method,**kwargs):
 c=s.client(service,config=Config(retries={'total_max_attempts':1},proxies={},connect_timeout=3,read_timeout=8))
 try:return getattr(c,method)(**kwargs)
 finally:c.close()
who=call('sts','get_caller_identity');assert who['Account']==context['account_id'] and who['Arn']==context['principal_arn']
cluster=call('eks','describe_cluster',name='idp-development')['cluster'];nodegroup=call('eks','describe_nodegroup',clusterName='idp-development',nodegroupName='idp-development-main')['nodegroup']
inputs=json.loads((base/'system-addons-window/foundation.tfvars.json').read_text());addons={n:call('eks','describe_addon',clusterName='idp-development',addonName=n)['addon'] for n in inputs['addon_versions']}
prefix=['kubectl','--kubeconfig',str(base/'kubeconfig'),'--context','idp-new-development','--request-timeout=20s'];env={k:v for k,v in os.environ.items() if k.lower() not in {'http_proxy','https_proxy','all_proxy'}}
def kube(args):return json.loads(subprocess.check_output(prefix+args,cwd=ROOT,env=env,timeout=40))
nodes=kube(['get','nodes','-o','json']);pods=kube(['get','pods','-n','kube-system','-o','json']);policies=kube(['get','networkpolicies','-n','kube-system','-o','json'])
checks={'cluster_active':cluster['status']=='ACTIVE','nodegroup_active':nodegroup['status']=='ACTIVE','one_node_ready':len(nodes['items'])==1 and any(v['type']=='Ready' and v['status']=='True' for v in nodes['items'][0]['status']['conditions']),'five_pinned_addons_active':len(addons)==5 and all(a['status']=='ACTIVE' and a['addonVersion']==inputs['addon_versions'][n] for n,a in addons.items()),'six_system_pods_ready':len(pods['items'])==6 and all(any(c['type']=='Ready' and c['status']=='True' for c in p['status'].get('conditions',[])) for p in pods['items']),'four_system_policies_retained':len(policies['items'])==4}
report={'observed_at':datetime.now(UTC).isoformat(),'checks':checks,'cluster':cluster,'nodegroup':nodegroup,'addons':addons,'nodes':nodes,'system_pods':pods,'success':all(checks.values()),'controller_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
p=window/'shared-foundation-after.json';fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
with os.fdopen(fd,'w') as h:json.dump(report,h,indent=2,default=str)
print(json.dumps({'status':'shared_foundation_verified' if all(checks.values()) else 'requires_review','checks':checks},indent=2));assert all(checks.values())
