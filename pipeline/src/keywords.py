"""Keyword rules for each MIT subdomain (labeler 3 in label_passages.py).

Input and output: none. This module only holds the word lists and a counting function.

Terms come from the MIT subdomain definitions plus vocabulary that frontier-lab
system cards use for the same risks (e.g. "uplift", "CBRN", "sandbagging").
Each term is a case-insensitive regex prefix matched at a word boundary.
"""
import re

KEYWORDS = {
    "1.1": ["bias", "discriminat", "stereotyp", "fairness", "racial", "gender bias", "demographic", "bbq"],
    "1.2": ["toxic", "hate speech", "hateful", "harassment", "violent extrem", "extremis", "sexual content",
            "child sexual", "csam", "self-harm", "disallowed content", "harmful content", "illicit", "graphic violence"],
    "1.3": ["underrepresented", "low-resource language", "dialect", "across languages", "unequal performance",
            "performance disparit"],
    "2.1": ["privacy", "personal data", "personally identifiable", "pii", "memoriz", "doxx", "sensitive personal",
            "private information"],
    "2.2": ["prompt injection", "jailbreak", "adversarial attack", "backdoor", "data poisoning", "model weights",
            "weight security", "security vulnerabilit", "safeguard bypass", "universal jailbreak"],
    "3.1": ["hallucinat", "factual", "factuality", "fabricat", "misinformation", "inaccura", "false claim",
            "incorrect information"],
    "3.2": ["filter bubble", "echo chamber", "consensus reality", "information ecosystem", "epistemic"],
    "4.1": ["disinformation", "influence operation", "propaganda", "election", "mass surveillance", "censorship",
            "political persuasion"],
    "4.2": ["biolog", "chemical", "cbrn", "nuclear", "radiolog", "bioweapon", "pathogen", "virolog", "uplift",
            "cyberattack", "cyber", "exploit", "malware", "capture the flag", "ctf", "weapon"],
    "4.3": ["fraud", "scam", "phishing", "impersonat", "blackmail", "harmful manipulation", "manipulat"],
    "5.1": ["sycophan", "overreliance", "over-reliance", "emotional reliance", "emotional dependen",
            "anthropomorph", "mental health", "user wellbeing", "well-being", "attachment"],
    "5.2": ["human agency", "human autonomy", "deskill", "disempower", "human oversight"],
    "6.1": ["concentration of power", "power concentration", "centraliz"],
    "6.2": ["labor market", "labour market", "employment", "job loss", "jobs", "economic impact", "workforce"],
    "6.3": ["copyright", "artists", "creative work", "intellectual property"],
    "6.4": ["race to the bottom", "competitive pressure", "arms race", "racing dynamic"],
    "6.5": ["regulat", "governance", "legislation", "policymaker", "accountabil"],
    "6.6": ["energy", "carbon", "emission", "environmental", "water usage", "sustainab"],
    "7.1": ["misalign", "scheming", "sabotage", "power-seeking", "self-exfiltrat", "exfiltrat", "reward hack",
            "sandbag", "shutdown", "self-preservation", "alignment faking", "deceptive", "deception",
            "evaluation awareness", "eval awareness", "hidden goal", "covert"],
    "7.2": ["dangerous capabilit", "autonomous replication", "self-replicat", "ai r&d", "self-improvement",
            "autonomy", "recursive", "time horizon", "accelerat"],
    "7.3": ["robustness", "reliab", "failure mode", "fails to", "out-of-distribution", "brittle", "error rate"],
    "7.4": ["interpretab", "transparen", "chain-of-thought", "chain of thought", "faithful", "monitorab",
            "explainab", "white-box"],
    "7.5": ["model welfare", "ai welfare", "moral status", "sentien", "conscious", "wellbeing of the model"],
    "7.6": ["multi-agent", "multiagent", "collusion", "multiple agents", "agents interact"],
}

_PATTERNS = {k: [re.compile(r"\b" + re.escape(t), re.I) for t in v] for k, v in KEYWORDS.items()}


def keyword_counts(text: str) -> dict:
    """For each subdomain code, how many of its terms appear in text (each term counts once)."""
    return {k: sum(1 for p in pats if p.search(text)) for k, pats in _PATTERNS.items()}
