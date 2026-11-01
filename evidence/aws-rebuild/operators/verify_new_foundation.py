"""Read back the original new-account foundation and create only its local kubeconfig."""
import os,json,subprocess,shutil,hashlib
from datetime import UTC,datetime
from pathlib import Path
import boto3
from botocore.config import Config
from platform_core.cloud_bootstrap import ROOT
os.umask(0o077)
base=ROOT/'.local/accounts/idp-new';context=json.loads((base/'context.json').read_text());inputs=json.loads((base/'foundation.tfvars.json').read_text())
windows=[p for p in sorted((base/'foundation-windows').iterdir()) if (p/'apply-result.json').is_file()]
assert windows,'Do not replace native verification with an in-progress metadata read'
window=windows[-1];result=json.loads((window/'apply-result.json').read_text());assert result['exit_code']==0
s=boto3.Session(profile_name='idp-new',region_name='us-east-1')
def call(service,method,**kwargs):
 c=s.client(service,config=Config(retries={'total_max_attempts':1},proxies={},connect_timeout=3,read_timeout=8))
 try:return getattr(c,method)(**kwargs)
 finally:c.close()
who=call('sts','get_caller_identity');assert who['Account']==context['account_id'] and who['Arn']==context['principal_arn']
cluster=call('eks','describe_cluster',name='idp-development')['cluster'];group=call('eks','describe_nodegroup',clusterName=cluster['name'],nodegroupName='idp-development-main')['nodegroup']
addons={n:call('eks','describe_addon',clusterName=cluster['name'],addonName=n)['addon'] for n in ['vpc-cni','kube-proxy','eks-pod-identity-agent']}
asg_names=[v['name'] for v in group['resources']['autoScalingGroups']];assert asg_names
groups=call('autoscaling','describe_auto_scaling_groups',AutoScalingGroupNames=asg_names)['AutoScalingGroups']
ids=[i['InstanceId'] for g in groups for i in g['Instances']];assert ids
instances=[i for r in call('ec2','describe_instances',InstanceIds=ids)['Reservations'] for i in r['Instances']]
volume_ids=[b['Ebs']['VolumeId'] for i in instances for b in i['BlockDeviceMappings'] if 'Ebs' in b];assert volume_ids
volumes=call('ec2','describe_volumes',VolumeIds=volume_ids)['Volumes'];vpc=cluster['resourcesVpcConfig']['vpcId']
nats=call('ec2','describe_nat_gateways',Filter=[{'Name':'vpc-id','Values':[vpc]}]);assert not nats.get('NextToken')
endpoints=call('ec2','describe_vpc_endpoints',Filters=[{'Name':'vpc-id','Values':[vpc]}]);assert not endpoints.get('NextToken')
checks={'cluster_active':cluster['status']=='ACTIVE','cluster_owned_by_new_account':cluster['arn'].split(':')[4]==context['account_id'],'kubernetes_pin':cluster['version']=='1.36','nodegroup_active':group['status']=='ACTIVE','single_private_worker':len(instances)==1 and instances[0]['InstanceType']=='m7i.large' and instances[0]['State']['Name']=='running' and not instances[0].get('PublicIpAddress'),'nodegroup_desired_one':group['scalingConfig']['desiredSize']==1,'encrypted_gp3_storage':bool(volumes) and all(v['Encrypted'] and v['VolumeType']=='gp3' for v in volumes),'required_initial_addons_active':all(a['status']=='ACTIVE' and a['addonVersion']==inputs['addon_versions'][n] for n,a in addons.items()),'private_endpoint_enabled':cluster['resourcesVpcConfig']['endpointPrivateAccess'] is True,'public_endpoint_single_operator':cluster['resourcesVpcConfig']['publicAccessCidrs']==inputs['operator_cidrs'],'control_plane_exports_disabled':all(not v['enabled'] for v in cluster.get('logging',{}).get('clusterLogging',[])),'one_available_nat':len([v for v in nats['NatGateways'] if v['State']=='available'])==1,'s3_gateway_endpoint_available':any(v['State']=='available' and v['VpcEndpointType']=='Gateway' and v['ServiceName']=='com.amazonaws.us-east-1.s3' for v in endpoints['VpcEndpoints'])}
def save(name,data):
 p=window/name;fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
 with os.fdopen(fd,'w') as h:json.dump(data,h,indent=2,default=str)
save('native-foundation-readback.json',{'observed_at':datetime.now(UTC).isoformat(),'cluster':cluster,'nodegroup':group,'addons':addons,'instances':instances,'volumes':volumes,'nat':nats,'endpoints':endpoints,'checks':checks})
assert all(checks.values()),'Preserve failed native checks; do not retry deployment'
kubeconfig={'apiVersion':'v1','kind':'Config','clusters':[{'name':'idp-new-development','cluster':{'server':cluster['endpoint'],'certificate-authority-data':cluster['certificateAuthority']['data']}}],'contexts':[{'name':'idp-new-development','context':{'cluster':'idp-new-development','user':'idp-new-operator'}}],'current-context':'idp-new-development','users':[{'name':'idp-new-operator','user':{'exec':{'apiVersion':'client.authentication.k8s.io/v1beta1','command':shutil.which('aws'),'args':['eks','get-token','--cluster-name',cluster['name'],'--region','us-east-1','--profile','idp-new'],'interactiveMode':'Never','provideClusterInfo':False}}}]}
p=base/'kubeconfig';fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
with os.fdopen(fd,'w') as h:json.dump(kubeconfig,h,indent=2)
command=['kubectl','--kubeconfig',str(p),'--context','idp-new-development','--request-timeout=20s']
p=subprocess.run(command+['get','nodes','-o','json'],cwd=ROOT,env={k:v for k,v in os.environ.items() if k.lower() not in {'http_proxy','https_proxy','all_proxy'}},capture_output=True,timeout=45)
save('node-read-result.json',{'exit_code':p.returncode,'stderr':p.stderr.decode(errors='replace')})
assert p.returncode==0,'Kubernetes access failed; preserve dedicated kubeconfig and inspect without widening access'
nodes=json.loads(p.stdout);save('nodes.json',nodes)
checks['kubernetes_operator_access_verified']=True
checks['single_node_ready']=len(nodes['items'])==1 and any(c['type']=='Ready' and c['status']=='True' for c in nodes['items'][0]['status']['conditions'])
save('verification-summary.json',{'observed_at':datetime.now(UTC).isoformat(),'checks':checks,'success':all(checks.values()),'controller_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),'scope':'Initial foundation only. CoreDNS/EBS activation, storage/network traffic proofs and application delivery remain separate.','state_or_resource_removal':False})
print(json.dumps({'status':'verified' if all(checks.values()) else 'requires_review','checks':checks,'system_addons_enabled':False,'workloads_deployed':False},indent=2))
