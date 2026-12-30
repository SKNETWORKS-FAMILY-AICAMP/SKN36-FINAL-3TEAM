"""비용이 나오는데 쓰지 않는 것으로 보이는 리소스를 찾는다. 읽기만 하고 아무것도 지우지 않는다.

    python3 infra/aws/check_resources.py

CloudShell에서 실행한다. 지워도 되는지는 사람이 확인한다 (README.md의 "모니터링").
요금을 받는 Cost Explorer API는 쓰지 않는다. 실제 금액은 Billing 화면과 예산 알림(00-budget.yaml)에서 본다.
"""

import json
import subprocess
import sys

REGION = "ap-southeast-2"
DATABASE_EXPORT = "united-pilates-dev-database"


def aws(*words):
    result = subprocess.run(["aws", *words, "--region", REGION, "--output", "json"], stdout=subprocess.PIPE, timeout=120)
    if result.returncode:  # 까닭은 aws가 stderr에 적는다.
        raise RuntimeError("could not read. See the message above")
    return json.loads(result.stdout or "{}")


def find_gateways():
    """NAT Gateway는 켜 두기만 해도 한 달에 약 47달러다. 하나는 정상이다."""
    items = aws("ec2", "describe-nat-gateways")["NatGateways"]
    found = [item["NatGatewayId"] for item in items if item["State"] in ("available", "pending")]
    servers = aws("ec2", "describe-instances", "--filters", "Name=instance-state-name,Values=running")["Reservations"]
    if len(found) == 1 and servers:
        return []
    return [f"{name} ({'more than one' if servers else 'no server is running'})" for name in found]


def find_servers():
    """멈춘 서버도 디스크 요금이 나온다."""
    filters = "Name=instance-state-name,Values=stopped"
    groups = aws("ec2", "describe-instances", "--filters", filters)["Reservations"]
    return [f"{item['InstanceId']} (stopped)" for group in groups for item in group["Instances"]]


def find_addresses():
    return [item["AllocationId"] for item in aws("ec2", "describe-addresses")["Addresses"] if "AssociationId" not in item]


def find_disks():
    items = aws("ec2", "describe-volumes", "--filters", "Name=status,Values=available")["Volumes"]
    return [f"{item['VolumeId']} ({item['Size']} GB)" for item in items]


def find_databases():
    """03 스택의 DB가 아닌 것. 복원하고 남은 DB가 여기에 나온다."""
    exports = aws("cloudformation", "list-exports")["Exports"]
    current = {item["Value"] for item in exports if item["Name"] == DATABASE_EXPORT}
    names = [item["DBInstanceIdentifier"] for item in aws("rds", "describe-db-instances")["DBInstances"]]
    return [name for name in names if name not in current]


def find_snapshots():
    """자동 백업은 7일 뒤에 지워지지만 직접 만든 것은 지울 때까지 남는다."""
    items = aws("rds", "describe-db-snapshots", "--snapshot-type", "manual")["DBSnapshots"]
    return [f"{item['DBSnapshotIdentifier']} ({str(item.get('SnapshotCreateTime', '-'))[:10]})" for item in items]


def find_logs():
    """보관 기간이 없는 로그는 계속 쌓인다."""
    return [item["logGroupName"] for item in aws("logs", "describe-log-groups")["logGroups"] if "retentionInDays" not in item]


CHECKS = [
    ("NAT Gateway", find_gateways),
    ("Stopped servers", find_servers),
    ("Unused public IP addresses", find_addresses),
    ("Unattached disks", find_disks),
    ("Databases outside the stack", find_databases),
    ("Manual database snapshots", find_snapshots),
    ("Logs kept forever", find_logs),
]


def main():
    failed = False
    for title, find in CHECKS:
        try:
            found = find()
        except (RuntimeError, OSError, KeyError, ValueError, subprocess.TimeoutExpired) as error:
            print(f"{title}: NOT CHECKED ({error if isinstance(error, RuntimeError) else type(error).__name__})")
            failed = True
            continue
        print(f"{title}: {len(found) or 'none'}")
        for item in found:
            print(f"  {item}")
    print("\nNothing was changed. Check each one before you delete it.")
    sys.exit(failed)


if __name__ == "__main__":
    main()
