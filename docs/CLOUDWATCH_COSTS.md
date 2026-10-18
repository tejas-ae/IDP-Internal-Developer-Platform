# Development telemetry

Continuous EKS control-plane log export is disabled in this learning environment to reduce ongoing telemetry overhead. Enable only the specific log types needed for a bounded diagnostic session, then disable them again. Terraform declares the same setting.

The logging-only update completed successfully. The cluster remains Active; its identity, access and network settings match the original configuration. The existing CloudWatch log group keeps seven-day retention. No logs, workloads, IAM policies or project resources were removed, and no general Terraform apply ran.

Disabled export leaves a gap in future control-plane audit and diagnostic history. Local structured logs, workflow histories and saved verification reports support the learning workflow, but cannot reconstruct missing cluster audit records. Buffered log delivery and existing storage may continue; disabling export does not establish zero charges.

The configuration passes all twelve existing local foundation mock cases and exact-source [verification run #70](https://github.com/tejas-ae/IDP-Internal-Developer-Platform/actions/runs/39170911175). Detailed execution readbacks remain private. Optional log shipping, Container Insights, custom metrics, Logs Insights scans and Live Tail are not needed for the current work. Basic service metrics and existing budget alerts remain separate.

[EKS logging behavior](https://docs.aws.amazon.com/eks/latest/userguide/control-plane-logs.html). Final shared teardown still requires explicit owner approval.
