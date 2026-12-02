import json
from pathlib import Path


def get_subway_findings():
    findings_path = Path(__file__).with_name("subway_findings.json")
    return json.loads(findings_path.read_text(encoding="utf-8"))

if __name__ == '__main__':
    print(get_subway_findings())
