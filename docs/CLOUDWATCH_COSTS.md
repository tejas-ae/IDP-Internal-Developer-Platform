# Reduce development log ingestion

The owner reported a CloudWatch Free Tier warning on October 18. A fresh **four-request read-only review** at **2026-10-18T22:06:41.189821+00:00** confirms that the retained development cluster exports API, audit and authenticator logs. Its exact log group reports **5,230,504,457 incoming bytes** summed across five daily metric points since October 1, **562,023,631 stored bytes**, and seven-day retention. These are operational metrics and may lag; they are not an account-wide billing meter. The owner's email separately reports 4.50266728 GB against a 5 GB allowance. Current credits, actual charges and other log sources remain unknown. [Sanitized receipt](../evidence/aws-foundations/cloudwatch-cost-review.json).

## Prepared change and current approval boundary

Source `d896026fdea3693a4e671000a274473e4069b3a3` changes only the development cluster's desired log-export list to empty and explains the tradeoff. Terraform validation and all **12 existing foundation mock cases pass** with dummy credentials. The first sandbox provider-start failure is retained privately. [Hosted run #70](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/39170911175) verifies this exact source; its complete result is not yet claimed here.

**Live export is still enabled.** Automatic approval review rejected the live EKS write because the general request to reduce usage did not explicitly approve losing future control-plane audit and diagnostic records. No update was dispatched. The exact private request, original cluster configuration, user-selected account/profile binding and request digest are saved for review. No workaround or indirect update is authorized.

The proposed single request is `UpdateClusterConfig` for **idp-development in us-east-1**, with logging only:

```json
{"clusterLogging":[{"types":["api","audit","authenticator","controllerManager","scheduler"],"enabled":false}]}
```

After explicit approval, recheck the original account, cluster ARN/creation identity, active status, unchanged access/network settings and current logging. Send that one logging-only update with its saved idempotency token. Preserve its response; if the result is uncertain, read back the original update rather than issuing another write. Verify `LoggingUpdate` is `Successful`, all five exports are disabled, cluster/access/network identity is unchanged and the original log group still has seven-day retention. Record the actual result separately from this unexecuted proposal. Do not run a general Terraform apply; it could contain unrelated changes. A later reviewed foundation plan must refresh state and observe the source-aligned logging setting.

The change creates a gap in **future Kubernetes control-plane audit and diagnostic history**. Existing local structured logs, workflow histories, CI reports and saved screenshots remain available, but do not reconstruct that missing audit history. Existing CloudWatch records continue their current seven-day expiry; no group, stream or event is deleted and retention is not shortened. No IAM policy, workload, node, endpoint, network or shared environment removal is included. Disabling export does not stop already-buffered delivery, reverse earlier ingestion or establish zero charges.

## Keep the learning workflow inexpensive

Use local structured logs, saved verification summaries and narrowly selected `kubectl logs` when needed. Do not enable log shipping agents, Container Insights, custom metrics, paid Logs Insights scans, Live Tail or new CloudWatch dashboards for this project without a concrete need and cost review. Basic AWS metrics and existing budget alerts remain separate. A shorter retention period reduces stored history; it does not prevent new ingestion charges. The free allowance and promotional credits are different limits. Avoid broad repeated polling and do not upload raw logs, account numbers or the warning email to GitHub.

## Evidence capture

No new screenshot is needed while approval is pending. After a successful approved update, open **AWS Console → EKS → Clusters → idp-development → Observability → Control plane logging**. Capture all five log types disabled and the cluster's Active status, using separate untouched originals if necessary. Exclude the account menu, ARN, email and credentials from the chosen window before capture. Save the original generated filenames/bytes under `evidence/aws-foundations/screenshots/`; wait for review before publication. No Logs Insights query or Live Tail is needed.

Actual denial/pending-work checks, continuous native handoff and ordered service removal/recovery/absence retain their existing order. This is a cost-control interruption, not project teardown. Final shared teardown still needs fresh explicit owner approval.

Sources: [EKS log export and charges](https://docs.aws.amazon.com/eks/latest/userguide/control-plane-logs.html), [CloudWatch free allowance and pricing](https://aws.amazon.com/cloudwatch/pricing/), checked October 18, 2026.
