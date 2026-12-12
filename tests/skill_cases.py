"""Read both existing evaluation formats without calling a model or exposing expected answers."""

import argparse
import json
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[1] / "skills"


def read_cases(directory, group):
    data = json.loads((directory / "evals" / f"{group}.json").read_text(encoding="utf-8"))
    if data.get("skill_name", data.get("skill")) != directory.name:
        raise ValueError(f"Skill mismatch in {directory.name}/{group}")
    cases = data.get("evals", data.get("test_cases"))
    if not isinstance(cases, list) or not cases:
        raise ValueError(f"No {group} for {directory.name}")
    for position, case in enumerate(cases):
        identifier = case.get("id", case.get("name", position))
        prompt = case.get("prompt", case.get("input"))
        expected = (
            case.get("should_trigger")
            if group == "triggers"
            else case.get("expectations", case.get("assertions"))
        )
        yield {
            "id": f"{directory.name}/{group}/{identifier}",
            "prompt": prompt,
            "expected": expected,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    skills = {p.parent.name: p.parent for p in SKILLS.glob("*/SKILL.md")}
    parser.add_argument("--skill", choices=sorted(skills))
    parser.add_argument("--group", choices=["triggers", "evals"])
    parser.add_argument(
        "--answers", action="store_true", help="Include marking criteria for review"
    )
    args = parser.parse_args()
    for name in sorted(skills):
        if args.skill and args.skill != name:
            continue
        for group in [args.group] if args.group else ["triggers", "evals"]:
            for case in read_cases(skills[name], group):
                if not args.answers:
                    del case["expected"]
                print(json.dumps(case, ensure_ascii=False))


if __name__ == "__main__":
    main()
