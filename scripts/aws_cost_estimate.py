"""Read official prices for the proposed small us-east-1 demonstration."""

from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from platform_core.local_environment import select_profile

ROOT = Path(__file__).resolve().parents[1]
REGION = "us-east-1"
QUOTES = (
    ("eks_standard", "AmazonEKS", "USE1-AmazonEKS-Hours:perCluster", "Hours", Decimal(24)),
    ("node_m7i_large", "AmazonEC2", None, "Hrs", Decimal(24)),
    ("nat_gateway", "AmazonEC2", "NatGateway-Hours", "Hrs", Decimal(24)),
    ("application_load_balancer", "AWSELB", "LoadBalancerUsage", "Hrs", Decimal(24)),
    ("one_load_balancer_capacity_unit", "AWSELB", "LCUUsage", "LCU-Hrs", Decimal(24)),
    ("three_public_ipv4_addresses", "AmazonVPC", "USE1-PublicIPv4:InUseAddress", "Hrs", Decimal(72)),
    ("ninety_gb_gp3_storage", "AmazonEC2", "EBS:VolumeUsage.gp3", "GB-Mo", Decimal(90) / 30),
)


def quote(name: str, service: str, usage: str | None, unit: str, quantity: Decimal) -> dict:
    filters = [("regionCode", REGION)]
    if usage:
        filters.append(("usagetype", usage))
    else:
        filters.extend(
            (
                ("instanceType", "m7i.large"),
                ("operatingSystem", "Linux"),
                ("tenancy", "Shared"),
                ("preInstalledSw", "NA"),
                ("capacitystatus", "Used"),
            )
        )
    if service == "AWSELB":
        filters.append(("operation", "LoadBalancing:Application"))
    encoded = [{"Type": "TERM_MATCH", "Field": field, "Value": value} for field, value in filters]
    r = subprocess.run(
        [
            "aws",
            "pricing",
            "get-products",
            "--service-code",
            service,
            "--region",
            REGION,
            "--filters",
            json.dumps(encoded),
            "--max-results",
            "100",
            "--no-paginate",
            "--output",
            "json",
            "--no-cli-pager",
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if r.returncode:
        raise RuntimeError(f"Official pricing query failed for {name}; no estimate was published")
    data = json.loads(r.stdout)
    if data.get("NextToken") or len(data["PriceList"]) != 1:
        raise RuntimeError(f"Expected one complete price product for {name}")
    product = json.loads(data["PriceList"][0])
    dimensions = [d for t in product["terms"]["OnDemand"].values() for d in t["priceDimensions"].values()]
    if len(dimensions) != 1 or dimensions[0]["unit"] != unit:
        raise RuntimeError(f"Unexpected price dimension for {name}")
    rate = Decimal(dimensions[0]["pricePerUnit"]["USD"])
    return {
        "item": name,
        "service_code": service,
        "filters": encoded,
        "sku": product["product"]["sku"],
        "unit": unit,
        "usd_per_unit": str(rate),
        "assumed_daily_quantity": str(quantity),
        "estimated_usd_per_day": str(rate * quantity),
        "description": dimensions[0]["description"],
    }


def main() -> None:
    source = Path(__file__).resolve()
    relative_source = str(source.relative_to(ROOT))
    source_bytes = source.read_bytes()
    committed = subprocess.run(
        ["git", "show", f"HEAD:{relative_source}"], cwd=ROOT, capture_output=True, check=False
    )
    select_profile(ROOT)
    rows = [quote(*item) for item in QUOTES]
    fixed = sum(Decimal(row["estimated_usd_per_day"]) for row in rows)
    allowance = Decimal("0.60")
    report = {
        "classification": "planning estimate; not measured spending or a spending cap",
        "source_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "source_state": "committed"
        if committed.returncode == 0 and committed.stdout == source_bytes
        else "working-tree",
        "input_checksums": {relative_source: hashlib.sha256(source_bytes).hexdigest()},
        "queried_at": datetime.now(UTC).isoformat(),
        "region": REGION,
        "source": "AWS Price List Query API, OnDemand terms",
        "rates": rows,
        "monthly_storage_conversion_days": 30,
        "fixed_and_selected_capacity_usd_per_day": str(fixed),
        "variable_usage_allowance_usd_per_day": str(allowance),
        "estimated_total_usd_per_day": str(fixed + allowance),
        "assumptions": [
            "One standard-support EKS cluster; no Auto Mode or managed capabilities",
            "One nonburstable m7i.large Linux node, one NAT gateway, and one ALB",
            "One ALB capacity unit continuously; actual capacity usage can differ",
            "Three public IPv4 addresses: one NAT and two ALB; actual allocation can differ",
            "90 GB gp3 at included base IOPS and throughput; storage billed while retained",
            "Allowance covers small S3/ECR/log/snapshot/data charges but cannot bound them",
            "No RDS application database, custom domain, or optional portal",
        ],
        "credit_eligibility_verified": False,
        "credit_expiry_verified": False,
        "aws_resources_created": 0,
    }
    destination = ROOT / "evidence/aws-foundations/cost-estimate.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, indent=2) + "\n")
    print(
        json.dumps(
            {"region": REGION, "estimated_usd_per_day": str(fixed + allowance), "aws_resources_created": 0}
        )
    )


if __name__ == "__main__":
    main()
