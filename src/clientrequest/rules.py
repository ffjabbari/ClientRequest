"""ClientRequest rules: what to process and when, configured in SSM (/clientrequest/rules/<name>), not in code (iteration.001).
A rule is a small JSON value. Four kinds:
  draft     {"does": "draft", "kind": "sql"}                                   draft the current request as that kind
  instruct  {"does": "instruct", "text": "...", "applies_to": ["sql"]}         an instruction added to drafts (all kinds if empty)
  when      {"does": "when", "mode": "manual"}                                  manual: draft only on "."; auto: as soon as a request appears
  list      {"does": "list", "items": ["manual", "postgres"]}                  apply several rules; "default" is the list every session starts with
"""
from __future__ import annotations
import json
import re
from typing import Any

PREFIX = "/clientrequest/rules/"
NAME = re.compile(r"^[a-z][a-z0-9-]{0,30}$")
DOES = ("draft", "instruct", "when", "list")
KINDS = ("sql", "program", "react")
DEFAULTS: dict[str, dict] = {
    "sql": {"does": "draft", "kind": "sql", "about": "Draft the current request as SQL"},
    "program": {"does": "draft", "kind": "program", "about": "Draft the current request as a Python program"},
    "react": {"does": "draft", "kind": "react", "about": "Draft the current request as a React UI"},
    "manual": {"does": "when", "mode": "manual", "about": "Draft only when Fred types a dot (.)"},
    "auto": {"does": "when", "mode": "auto", "about": "Draft as soon as a request appears"},
    "postgres": {"does": "instruct", "applies_to": ["sql"], "text": "Use PostgreSQL syntax, and add indexes for the joins.",
                 "about": "SQL drafts in PostgreSQL"},
    "default": {"does": "list", "items": ["manual"], "about": "The rules every session starts with"},
}


class RuleError(ValueError):
    pass


def clean(name: str, rule: Any) -> dict:
    """Check a rule before it is saved; refuse anything malformed."""
    if not NAME.match(name or ""):
        raise RuleError("a rule name is lowercase letters, digits and dashes, starting with a letter (at most 31)")
    if not isinstance(rule, dict) or rule.get("does") not in DOES:
        raise RuleError(f"a rule needs does: one of {', '.join(DOES)}")
    does, about = rule["does"], str(rule.get("about", ""))[:200]
    if does == "draft":
        if rule.get("kind") not in KINDS:
            raise RuleError(f"a draft rule needs kind: one of {', '.join(KINDS)}")
        return {"does": does, "kind": rule["kind"], "about": about}
    if does == "instruct":
        text = str(rule.get("text", "")).strip()
        if not 3 <= len(text) <= 1000:
            raise RuleError("an instruct rule needs text (3 to 1,000 characters)")
        applies = [k for k in (rule.get("applies_to") or []) if k in KINDS]
        return {"does": does, "text": text, "applies_to": applies, "about": about}
    if does == "when":
        if rule.get("mode") not in ("auto", "manual"):
            raise RuleError("a when rule needs mode: auto or manual")
        return {"does": does, "mode": rule["mode"], "about": about}
    items = [str(x) for x in (rule.get("items") or []) if NAME.match(str(x))]
    if name in items:
        raise RuleError("a list can't contain itself")
    return {"does": does, "items": items[:20], "about": about}


class MemoryStore:
    """Rules kept in memory (tests, and the fallback when SSM can't be reached)."""
    def __init__(self, rules: dict | None = None):
        self.rules = {k: dict(v) for k, v in (rules if rules is not None else DEFAULTS).items()}

    def load(self) -> dict[str, dict]:
        return {k: dict(v) for k, v in self.rules.items()}

    def put(self, name: str, rule: dict) -> dict:
        self.rules[name] = clean(name, rule)
        return self.rules[name]

    def delete(self, name: str) -> None:
        if name == "default":
            raise RuleError("the default list can be changed but not deleted")
        self.rules.pop(name, None)


class SSMStore(MemoryStore):
    """Rules in SSM Parameter Store, one String parameter per rule; history and the console come with SSM."""
    def __init__(self, profile: str, region: str, prefix: str = PREFIX, client=None):
        if client is None:
            import boto3
            client = boto3.Session(profile_name=profile, region_name=region).client("ssm")
        self.ssm, self.prefix = client, prefix
        super().__init__({})

    def load(self) -> dict[str, dict]:
        out, token = {}, None
        while True:
            r = self.ssm.get_parameters_by_path(Path=self.prefix, Recursive=False, **({"NextToken": token} if token else {}))
            for p in r["Parameters"]:
                name = p["Name"][len(self.prefix):]
                try:
                    out[name] = clean(name, json.loads(p["Value"]))
                except (ValueError, RuleError):
                    continue  # a malformed rule is skipped, not fatal
            token = r.get("NextToken")
            if not token:
                break
        self.rules = out
        return {k: dict(v) for k, v in out.items()}

    def put(self, name: str, rule: dict) -> dict:
        r = clean(name, rule)
        self.ssm.put_parameter(Name=self.prefix + name, Value=json.dumps(r), Type="String", Overwrite=True)
        self.rules[name] = r
        return r

    def delete(self, name: str) -> None:
        if name == "default":
            raise RuleError("the default list can be changed but not deleted")
        try:
            self.ssm.delete_parameter(Name=self.prefix + name)
        except self.ssm.exceptions.ParameterNotFound:
            pass
        self.rules.pop(name, None)


def expand(names: list[str], rules: dict, seen: set | None = None) -> list[str]:
    """Rule names with lists opened up, in order, each once."""
    seen = seen if seen is not None else set()
    out = []
    for n in names:
        if n in seen or n not in rules:
            continue
        seen.add(n)
        if rules[n]["does"] == "list":
            out += expand(rules[n]["items"], rules, seen)
        else:
            out.append(n)
    return out
