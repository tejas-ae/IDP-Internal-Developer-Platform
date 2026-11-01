"""Independently verify the five addons and system policies without workload writes."""
import os,json,hashlib,subprocess
from pathlib import Path
from datetime import UTC,datetime
import boto3
from botocore.config import Config
from platform_core.cloud_bootstrap import ROOT
from platform_core.cloud_system_network import validate_policy_objects
os.umask(0o077)
base=ROOT/'.local/accounts/idp-new';window=base/'system-addons-window';context=json.loads((base/'context.json').read_text());inputs=json.loads((window/'foundation.tfvars.json').read_text());result=json.loads((window/'apply-result.json').read_text());assert result['exit_code']==0
s=boto3.Session(profile_name='idp-new',region_name='us-east-1')
def call(service,method,**kwargs):
 c=s.client(service,config=Config(retries={'total_max_attempts':1},proxies={},connect_timeout=3,read_timeout=8))
 try:return getattr(c,method)(**kwargs)
 finally:c.close()
who=call('sts','get_caller_identity');assert who['Account']==context['account_id'] and who['Arn']==context['principal_arn']
addons={name:call('eks','describe_addon',clusterName='idp-development',addonName=name)['addon'] for name in inputs['addon_versions']}
checks={'all_five_addons_active':all(a['status']=='ACTIVE' for a in addons.values()),'all_addon_versions_match_review':all(a['addonVersion']==inputs['addon_versions'][name] for name,a in addons.items()),'addon_health_issues_absent':all(not a.get('health',{}).get('issues') for a in addons.values())}
def save(name,data):
 raw=data if isinstance(data,bytes) else (json.dumps(data,indent=2,default=str)+'\n').encode();fd=os.open(window/name,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
 with os.fdopen(fd,'wb') as h:h.write(raw)
save('native-addons.json',{'observed_at':datetime.now(UTC).isoformat(),'addons':addons,'checks':checks})
assert all(checks.values())
prefix=['kubectl','--kubeconfig',str(base/'kubeconfig'),'--context','idp-new-development','--request-timeout=20s']
env={k:v for k,v in os.environ.items() if k.lower() not in {'http_proxy','https_proxy','all_proxy'}}
def run(name,args,timeout=45):
 p=subprocess.run(prefix+args,cwd=ROOT,env=env,capture_output=True,timeout=timeout);save(name+'.stdout',p.stdout);save(name+'.stderr',p.stderr);assert p.returncode==0,'Readiness command failed; preserve actual result';return p.stdout
for resource in ['deployment/coredns','deployment/ebs-csi-controller','daemonset/ebs-csi-node']:
 name=resource.replace('/','-');print(json.dumps({'status':'checking_rollout','resource':resource}),flush=True);run(name,['rollout','status','-n','kube-system',resource,'--timeout=120s'],timeout=150);checks[name+'_ready']=True
expected=json.loads((ROOT/'deploy/aws/system-network.json').read_text())['items'];observed=json.loads(run('network-policies',['get','networkpolicies','-n','kube-system','-o','json']))['items'];validate_policy_objects(expected,observed);checks['four_exact_system_policies_present']=len(observed)==4
nodes=json.loads(run('nodes',['get','nodes','-o','json']));checks['single_node_ready']=len(nodes['items'])==1 and any(c['type']=='Ready' and c['status']=='True' for c in nodes['items'][0]['status']['conditions'])
pods=json.loads(run('system-pods',['get','pods','-n','kube-system','-o','json']));save('system-pods.json',pods)
checks['all_observed_system_pods_ready']=bool(pods['items']) and all(v['status'].get('phase')=='Running' and any(c['type']=='Ready' and c['status']=='True' for c in v['status'].get('conditions',[])) for v in pods['items'])
summary={'observed_at':datetime.now(UTC).isoformat(),'success':all(checks.values()),'checks':checks,'system_pod_count':len(pods['items']),'controller_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),'limits':['Policy presence and addon readiness are not pod-traffic enforcement or PVC recovery proofs.','No application deployment, endpoint proof or writer-denial/removal proof is established.'],'resource_deletion':False,'shared_teardown':False}
save('verification-summary.json',summary);print(json.dumps(summary,indent=2),flush=True)
raise SystemExit(0 if summary['success'] else 2)
