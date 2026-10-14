# AWS System Bootstrap

The cluster configuration enables strict VPC CNI network enforcement. Ordinary pods start denied until their allow policies exist. Host-network system agents are exempt and belong to the trusted operator boundary.

The initial foundation plan installs the Pod Identity agent, VPC CNI, kube-proxy and a private worker. CoreDNS and EBS CSI remain disabled until `system-network.json` is installed on the new cluster with a dedicated private kubeconfig/context. Then review a fresh plan that enables `system_addons_enabled`; do not reuse the initial plan.

The prepared policies target only kube-system. CoreDNS accepts cluster DNS requests and reaches VPC DNS/private API endpoints. EBS CSI reaches DNS, private HTTPS API endpoints, external AWS HTTPS APIs and the Pod Identity agent at `169.254.170.23:80`. That agent address differs from EC2 instance metadata at `169.254.169.254`; metadata is not granted. The policies use the reviewed `10.42.0.0/16` profile and must be revised together if that network changes.

These policies are not installed or proven on AWS yet. Before enabling ordinary addons, check exact object content, namespace, ownership labels and live addon pod selectors. Before applications, verify allowed DNS/AWS calls, denied pod connections, denied metadata access and restricted admission. A NetworkPolicy's presence alone does not prove enforcement. Application/platform policies and controller webhooks are subsequent work.

Never use the existing default kubeconfig for cloud commands. The dedicated AWS context will be `idp-aws`; local kind verification remains `kind-idp-local` with its own file. Preserve both and specify the intended file/context on every operation.
