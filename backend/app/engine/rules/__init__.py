from app.engine.rules.base import Rule
from app.engine.rules.ebs_unattached import UnattachedEBSRule
from app.engine.rules.ec2_idle import IdleEC2Rule
from app.engine.rules.ec2_underutilized import UnderutilizedEC2Rule
from app.engine.rules.high_cost import HighCostResourceRule

# Execution order matters: the underutilization rule skips instances already flagged as idle.
RULES: list[Rule] = [UnattachedEBSRule(), IdleEC2Rule(), UnderutilizedEC2Rule(), HighCostResourceRule()]
RULES_BY_ID: dict[str, Rule] = {rule.meta.rule_id: rule for rule in RULES}

__all__ = ["RULES", "RULES_BY_ID", "Rule"]
