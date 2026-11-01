"""Read new-account quota and node prerequisites; request no increases."""
import json,os
from datetime import UTC,datetime
from concurrent.futures import ThreadPoolExecutor
import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from platform_core.cloud_bootstrap import ROOT
os.umask(0o077)
base=ROOT/'.local/accounts/idp-new';expected=json.loads((base/'context.json').read_text())
s=boto3.Session(profile_name='idp-new',region_name='us-east-1')
def call(service,method,**kwargs):
 c=s.client(service,config=Config(retries={'total_max_attempts':1},proxies={},connect_timeout=3,read_timeout=8))
 try:
  return {'status':'read','data':getattr(c,method)(**kwargs)}
 except ClientError as e:return {'status':'unavailable','error_code':e.response['Error']['Code']}
 except Exception as e:return {'status':'unavailable','error_type':type(e).__name__}
 finally:c.close()
r=call('sts','get_caller_identity');assert r['status']=='read' and r['data']['Account']==expected['account_id'] and r['data']['Arn']==expected['principal_arn']
queries=[('standard_vcpu','service-quotas','get_service_quota',{'ServiceCode':'ec2','QuotaCode':'L-1216C47A'}),('elastic_ip','service-quotas','get_service_quota',{'ServiceCode':'ec2','QuotaCode':'L-0263D0A3'}),('vpc','service-quotas','get_service_quota',{'ServiceCode':'vpc','QuotaCode':'L-F678F1CE'}),('nat_per_zone','service-quotas','get_service_quota',{'ServiceCode':'vpc','QuotaCode':'L-FE5A380F'}),('eks_versions','eks','describe_cluster_versions',{}),('node_type','ec2','describe_instance_types',{'InstanceTypes':['m7i.large']}),('node_offering','ec2','describe_instance_type_offerings',{'LocationType':'availability-zone-id','Filters':[{'Name':'instance-type','Values':['m7i.large']},{'Name':'location','Values':['use1-az1']}]}),('node_ami_release','ssm','get_parameter',{'Name':'/aws/service/eks/optimized-ami/1.36/amazon-linux-2023/x86_64/standard/recommended/release_version'})]
def run(q):return q[0],call(q[1],q[2],**q[3])
with ThreadPoolExecutor(max_workers=4) as pool:results=dict(pool.map(run,queries))
raw={'observed_at':datetime.now(UTC).isoformat(),'profile':'idp-new','region':'us-east-1','results':results,'cloud_writes':0,'quota_increases_requested':False}
p=base/'regional-preflight.json';fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
with os.fdopen(fd,'w') as h:json.dump(raw,h,default=str,indent=2)
summary={}
for k,r in results.items():
 if r['status']!='read':summary[k]=r;continue
 d=r['data']
 if 'Quota' in d:summary[k]={'limit':d['Quota']['Value'],'adjustable':d['Quota']['Adjustable']}
 elif k=='eks_versions':summary[k]=[{t:v.get(t) for t in ['clusterVersion','versionStatus','endOfStandardSupportDate']} for v in d['clusterVersions'] if v['clusterVersion']=='1.36'];summary[k+'_complete']=not bool(d.get('nextToken'))
 elif k=='node_type':summary[k]={'vcpus':d['InstanceTypes'][0]['VCpuInfo']['DefaultVCpus'],'memory_mib':d['InstanceTypes'][0]['MemoryInfo']['SizeInMiB']}
 elif k=='node_offering':summary[k]={'offered':bool(d['InstanceTypeOfferings']),'complete':not bool(d.get('NextToken'))}
 elif k=='node_ami_release':summary[k]={'version':d['Parameter']['Value']}
print(json.dumps(summary,indent=2,default=str))
