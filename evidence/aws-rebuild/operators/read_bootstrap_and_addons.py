"""Read back new storage and collect current foundation inputs; no cloud writes."""
import os,json,ipaddress,urllib.request,ssl
from pathlib import Path
from datetime import UTC,datetime
from concurrent.futures import ThreadPoolExecutor
import boto3,certifi
from botocore.config import Config
from platform_core.cloud_bootstrap import ROOT
os.umask(0o077)
base=ROOT/'.local/accounts/idp-new';context=json.loads((base/'context.json').read_text());inputs=json.loads((base/'bootstrap.tfvars.json').read_text())
s=boto3.Session(profile_name='idp-new',region_name='us-east-1')
def call(service,method,**kwargs):
 c=s.client(service,config=Config(retries={'total_max_attempts':1},proxies={},connect_timeout=3,read_timeout=8))
 try:return getattr(c,method)(**kwargs)
 finally:c.close()
who=call('sts','get_caller_identity');assert who['Account']==context['account_id'] and who['Arn']==context['principal_arn']
kw={'Bucket':inputs['state_bucket_name'],'ExpectedBucketOwner':context['account_id']}
methods=['get_bucket_location','get_bucket_versioning','get_bucket_encryption','get_public_access_block','get_bucket_ownership_controls','get_bucket_policy']
def read_bucket(method):return method,call('s3',method,**kw)
with ThreadPoolExecutor(max_workers=4) as pool:settings=dict(pool.map(read_bucket,methods))
policy=json.loads(settings['get_bucket_policy']['Policy'])
checks={'region':settings['get_bucket_location'].get('LocationConstraint') is None,'versioning':settings['get_bucket_versioning'].get('Status')=='Enabled','encryption':settings['get_bucket_encryption']['ServerSideEncryptionConfiguration']['Rules'][0]['ApplyServerSideEncryptionByDefault']['SSEAlgorithm']=='AES256','public_access_block':all(settings['get_public_access_block']['PublicAccessBlockConfiguration'].get(k) is True for k in ['BlockPublicAcls','IgnorePublicAcls','BlockPublicPolicy','RestrictPublicBuckets']),'owner_enforced':settings['get_bucket_ownership_controls']['OwnershipControls']['Rules']==[{'ObjectOwnership':'BucketOwnerEnforced'}],'tls_required':any(v.get('Effect')=='Deny' and v.get('Condition',{}).get('Bool',{}).get('aws:SecureTransport') in ['false',False] for v in policy['Statement'])}
assert all(checks.values())
def save(name,value):
 p=base/name;fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
 with os.fdopen(fd,'w') as h:json.dump(value,h,indent=2,default=str)
save('bootstrap-native-readback.json',{'observed_at':datetime.now(UTC).isoformat(),'settings':settings,'checks':checks,'cloud_writes':0})
old=json.loads((ROOT/'.local/cloud/foundation.tfvars.json').read_text())
names=['vpc-cni','kube-proxy','coredns','eks-pod-identity-agent','aws-ebs-csi-driver']
def addon(name):
 d=call('eks','describe_addon_versions',addonName=name,kubernetesVersion='1.36');assert not d.get('nextToken')
 compatible=[v for a in d['addons'] for v in a.get('addonVersions',[]) if 'amd64' in v.get('architecture',[]) and any(c.get('clusterVersion')=='1.36' for c in v.get('compatibilities',[]))]
 preferred=old['addon_versions'][name]
 match=[v for v in compatible if v['addonVersion']==preferred]
 if match:return name,preferred,'retained_previous_compatible_pin'
 default=[v for v in compatible if any(c.get('clusterVersion')=='1.36' and c.get('defaultVersion') for c in v['compatibilities'])];assert len(default)==1
 return name,default[0]['addonVersion'],'previous_pin_unavailable_verified_default'
with ThreadPoolExecutor(max_workers=5) as pool:chosen=list(pool.map(addon,names))
save('addon-selection.json',{'observed_at':datetime.now(UTC).isoformat(),'selection':chosen})
def address(url):
 opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=certifi.where())))
 with opener.open(url,timeout=5) as response:ip=ipaddress.ip_address(response.read(100).decode().strip())
 assert ip.version==4 and ip.is_global
 return str(ip)
try:
 with ThreadPoolExecutor(max_workers=2) as pool:ips=list(pool.map(address,['https://checkip.amazonaws.com','https://api.ipify.org']))
 assert len(set(ips))==1,'Public addresses disagree'
 save('operator-address.json',{'observed_at':datetime.now(UTC).isoformat(),'addresses':ips,'sources':['https://checkip.amazonaws.com','https://api.ipify.org'],'single_address_agrees':True})
 print(json.dumps({'storage_checks':checks,'addons_selected':{n:{'version':v,'reason':why} for n,v,why in chosen},'operator_address_agrees':True}))
except Exception as e:
 save('operator-address-unresolved.json',{'observed_at':datetime.now(UTC).isoformat(),'error_type':type(e).__name__,'requires_network_review':True})
 print(json.dumps({'storage_checks':checks,'addons_selected':True,'operator_address_agrees':False,'error_type':type(e).__name__}))
