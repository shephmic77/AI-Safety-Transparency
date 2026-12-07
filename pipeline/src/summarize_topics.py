"""Short, grounded summaries of what each lab and evaluator says about each MIT risk category.

  ANTHROPIC_API_KEY=... python summarize_topics.py             # all units (cached)
  python summarize_topics.py --dry-run                          # list the units, no API calls
  python summarize_topics.py --only 7.2:Anthropic,4.2:OpenAI    # only some units

A unit is one risk category and one source group (a lab, or an evaluator organisation).
For each unit the script sends up to 12 of that group's passages to a Claude model and asks
for 1 to 3 sentences, each listing the passages it rests on. A second call then checks every
sentence against only the passages it cites. A unit with an unsupported sentence is written
again once; a sentence that still fails is dropped. A passage that starts in the middle of a
sentence loses that first fragment before it is sent, because the fragment can hide who is speaking.
A unit comes back as off_topic when its passages are not about the category (a labeling error).

Input:  data/processed/integrated_passages.csv, mit_taxonomy.csv, passages.csv, emb_passages.npy,
        emb_mit_defs.npy, data/sources.csv
Output: outputs/topic_summaries.json. It holds the summaries and their citations (document,
page, link) and no passage text. Model responses are cached in data/raw/llm_summary_cache.json
(local only), so a second run makes no API calls unless the inputs change.

Note: the cache key includes the full prompt text, so any edit to a prompt below sends every
unit to the API again.
"""
import argparse
import hashlib
import json
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import numpy as np
import pandas as pd

from common import OUT, PROC, RAW, SOURCES_CSV, UNMAPPED, page_link

MODEL = os.environ.get("SUMMARY_MODEL", "claude-haiku-5-5")
PRICE_PER_MTOK = {"claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5-5": (2.00, 10.00)}  # input, output (USD)
EFFORT = "medium"
MAX_PASSAGES = 12      # passages sent per unit
PER_REPORT = 2         # at least this many from each report, when available
MAX_WORDS = 60         # word limit for one unit's whole summary (all sentences together)
PROMPT_VERSION = "v7"  # part of the cache key: raise it to force fresh answers
CACHE = RAW / "llm_summary_cache.json"
RESULT = OUT / "topic_summaries.json"
LAB_ORDER = ["Anthropic", "Google DeepMind", "Meta AI", "Moonshot", "OpenAI"]
NAME_IN_TEXT = {"Independent (Yong et al.)": "Yong et al."}   # how a group is named inside a sentence
PLURAL = {"Yong et al."}                                      # groups that take "report", not "reports"
# The METR report on AI R&D at Anthropic is filed under one model in sources.csv, but it assesses the
# company's research as a whole. Show that in the passage header so summaries do not pin it on one model.
SUBJECT = {"metr_anthropic_rd": "Anthropic as a company (not one model)"}

GEN_SYSTEM = (
    "You write short, factual summaries for a public website that compares what AI developers and "
    "independent evaluators say about AI risks in their published safety reports. Readers check each "
    "summary against quoted passages, so every claim must be traceable to the passages you are given."
)

GEN_SCHEMA = {
    "type": "object",
    "properties": {
        "off_topic": {"type": "boolean"},
        "sentences": {"type": "array", "items": {
            "type": "object",
            "properties": {"text": {"type": "string"}, "cites": {"type": "array", "items": {"type": "string"}}},
            "required": ["text", "cites"], "additionalProperties": False}},
    },
    "required": ["off_topic", "sentences"], "additionalProperties": False,
}

CHECK_SCHEMA = {
    "type": "object",
    "properties": {"supported": {"type": "boolean"}, "problem": {"type": "string"}},
    "required": ["supported", "problem"], "additionalProperties": False,
}


class CallFailed(Exception):
    """An API call failed, or a dry run needed a response that is not in the cache."""


# ---------- data ----------
def load():
    """Risk-relevant passages, taxonomy, row-aligned passage vectors, definition vectors, and PDF flags."""
    df = pd.read_csv(PROC / "integrated_passages.csv", dtype={"risk_subdomain": str})
    tax = pd.read_csv(PROC / "mit_taxonomy.csv", dtype={"subdomain": str})
    src = pd.read_csv(SOURCES_CSV)
    is_pdf = dict(zip(src.doc_id, src.format.eq("pdf")))
    defs = np.load(PROC / "emb_mit_defs.npy")
    E = np.load(PROC / "emb_passages.npy")
    pid = pd.read_csv(PROC / "passages.csv").passage_id
    E = E[pd.Index(pid).get_indexer(df.passage_id)]          # same alignment as build_site_data.py
    df["row"] = range(len(df))
    rel = df[(df.risk_subdomain != UNMAPPED) & ~df.is_duplicate]
    qvec = {c: defs[i] for i, c in enumerate(tax.subdomain)}
    return rel, tax, E, qvec, is_pdf


def pick(g):
    """Up to MAX_PASSAGES passages: the top PER_REPORT from each report, then the best of the rest."""
    g = g.sort_values("s", ascending=False)
    head = g.groupby("doc_id", sort=False).head(PER_REPORT)
    sel = pd.concat([head, g.drop(head.index)]).head(MAX_PASSAGES)
    return sel.sort_values(["report_date", "doc_id", "s"], ascending=[True, True, False]).reset_index(drop=True)


def build_units(rel, tax, E, qvec):
    """One unit per (risk category, source group), with its selected passages labeled P1, P2, ..."""
    units = []
    for c in tax.subdomain:
        for group, g in rel[rel.risk_subdomain == c].groupby("developer"):
            g = g.assign(s=E[g.row.values] @ qvec[c])
            sel = pick(g)
            sel["pid"] = [f"P{i + 1}" for i in range(len(sel))]
            units.append({"code": c, "group": group, "kind": g.source_type.iloc[0], "n": len(g), "sel": sel})
    order = {name: i for i, name in enumerate(LAB_ORDER)}
    units.sort(key=lambda u: (u["code"], u["kind"] != "lab", order.get(u["group"], 99), u["group"]))
    return units


def strip_fragment(text):
    """Drop a leading sentence fragment. A passage cut from the middle of a sentence can lose who is
    speaking (for example the end of a quoted outside evaluator), so its first partial sentence is not sent."""
    text = " ".join(str(text).split())
    first = text.split(" ", 1)[0]
    if not (text[:1].islower() and first.isalpha()):        # model names such as o3 or gpt-5-main are kept
        return text
    m = re.search(r"[.!?][\"')\]\u201d]*\s+(?=[A-Z0-9\u25cf\u2022\[(\"\u201c])", text[:400])
    return text[m.end():] if m and len(text) - m.end() >= 80 else text


def render(rows):
    """Passages as prompt text, each with a header: [id] model | document | page."""
    return "\n\n".join(f"[{r.pid}] {SUBJECT.get(r.doc_id, r.model)} | {r.doc_title} | page {r.page}\n"
                       f"{strip_fragment(r.text)}" for r in rows.itertuples())


# ---------- prompts ----------
def gen_prompt(u, cat, feedback=None):
    """Prompt that asks for the summary. feedback holds the checker's objections on a second try."""
    group, sel = NAME_IN_TEXT.get(u["group"], u["group"]), u["sel"]
    who = (f"{group} is an independent evaluator. The models named in the passage headers are the ones it "
           f"evaluated, not models it built." if u["kind"] == "evaluator"
           else f"{group} is the developer of the models named in the passage headers.")
    verb = "report" if group in PLURAL else "reports"
    read = (f"These are {len(sel)} of the {u['n']} passages" if u["n"] > len(sel)
            else f"These are all {len(sel)} passages" if len(sel) > 1 else "This is the only passage")
    p = f"""Risk category: {cat['subdomain']} {cat['name']}
Definition: {cat['definition']}

Source: {group}. {who}
{read} from {group}'s reports that an automatic labeler assigned to this risk category. Each starts with a header: [id] model | document | page.

{render(sel)}

Task: say what {group} reports about this risk category, based only on these passages.

Rules:
- 1 to 3 sentences, at most {MAX_WORDS} words in total. Plain English, for example "{group} {verb} that ...".
- Write in the third person throughout. Never use "we", "our" or "us", even when a passage does.
- Use only claims the passages support. Add no background knowledge and do not infer what is not written.
- Prefer what the reports found, measured or decided over general descriptions of the risk, when the passages contain such findings.
- If the passages cover several models and more than one has findings, do not describe only one of them.
- Keep the conditions and qualifiers that a passage attaches to a result.
- When a result is about one model, name that model.
- Each sentence must stand on its own: it names {group} or the model it is about. Do not write "the model" or "the models" without the name.
- Write about the reports, not about this task. Never mention "the passages".
- Keep numbers exact and say what they measure.
- Do not use evaluative words of your own, such as "robust", "comprehensive", "strong" or "thorough".
- Paraphrase. Do not copy more than a few words in a row from a passage.
- No em dashes and no semicolons.
- For each sentence, list the ids of the passages it rests on, for example ["P2", "P5"]. Every sentence needs at least one id. List only passages that directly support that sentence.
- If the reports mention this risk only in passing, describe in one sentence what they mention, and stop there.
- Never state that a report lacks something (results, tests, findings). You see only part of each report.
- If the passages are not about this risk category at all (a labeling mistake), set off_topic to true and return no sentences."""
    if feedback:
        p += ("\n\nA checker rejected parts of your previous draft:\n" + feedback +
              "\nWrite a corrected version that follows every rule. Leave out any claim you cannot support.")
    return p


def check_prompt(u, sentence, cited):
    """Prompt that asks whether one sentence is supported by the passages it cites."""
    return f"""You are checking one sentence of a summary against source passages. Be strict.

Sentence: "{sentence}"

The sentence cites these passages from reports by {NAME_IN_TEXT.get(u['group'], u['group'])}. Each starts with a header: [id] model | document | page.

{render(cited)}

Is every factual claim in the sentence directly supported by these passages alone? Check that:
- the model and the organisation named in the sentence match the passages and their headers,
- every number matches exactly and measures what the sentence says it measures,
- nothing is added, generalised or made stronger than what the passages state.
An attribution such as "{NAME_IN_TEXT.get(u['group'], u['group'])} reports that" is fine and needs no support.

Set supported to true only if all of this holds. Otherwise set it to false and say in one short sentence what is not supported. If it is supported, leave problem empty."""


# ---------- model calls (cached) ----------
class Runner:
    """Makes model calls through a file cache, safe to share between threads."""

    def __init__(self, dry=False):
        self.cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}
        self.lock = threading.Lock()
        self.used = {}          # cache keys this run needed (fresh or cached)
        self.fresh = 0
        self.dry = dry
        self.client = None

    def call(self, system, user, schema, tag):
        """Cached call: return the parsed JSON answer, asking the API only on a cache miss."""
        key = hashlib.sha256(json.dumps([MODEL, EFFORT, PROMPT_VERSION, tag, system, user]).encode()).hexdigest()
        with self.lock:
            hit = self.cache.get(key)
        if hit is None:
            if self.dry:
                raise CallFailed("not cached (dry run)")
            hit = self._request(system, user, schema)
            with self.lock:
                self.cache[key] = hit
                self.fresh += 1
                CACHE.write_text(json.dumps(self.cache))
        with self.lock:
            self.used[key] = hit
        return hit["out"]

    def _request(self, system, user, schema):
        """One API call with a JSON schema answer. Raises CallFailed on any error."""
        import anthropic
        if self.client is None:
            self.client = anthropic.Anthropic(max_retries=5)
        try:
            kw = {"system": system} if system else {}
            r = self.client.messages.create(
                model=MODEL, max_tokens=6000, messages=[{"role": "user", "content": user}],
                output_config={"effort": EFFORT, "format": {"type": "json_schema", "schema": schema}}, **kw)
        except anthropic.RateLimitError as e:
            raise CallFailed(f"rate limited after retries: {e.message}")
        except anthropic.APIStatusError as e:
            raise CallFailed(f"API error {e.status_code}: {e.message}")
        except anthropic.APIConnectionError as e:
            raise CallFailed(f"network error: {e}")
        if r.stop_reason != "end_turn":
            raise CallFailed(f"stopped with {r.stop_reason}")
        text = next(b.text for b in r.content if b.type == "text")
        u = r.usage
        return {"out": json.loads(text),
                "in": u.input_tokens + (u.cache_creation_input_tokens or 0) + (u.cache_read_input_tokens or 0),
                "out_tok": u.output_tokens}

    def totals(self):
        """Token counts and cost of every call this run used (cached or fresh)."""
        tin = sum(v["in"] for v in self.used.values())
        tout = sum(v["out_tok"] for v in self.used.values())
        price = PRICE_PER_MTOK.get(MODEL)
        cost = None if price is None else round((tin * price[0] + tout * price[1]) / 1e6, 4)
        return {"calls": len(self.used), "input_tokens": tin, "output_tokens": tout, "cost_usd": cost}


# ---------- one unit ----------
def tidy(text):
    """Replace en and em dashes and semicolons with plain wording, as the site style requires."""
    text = re.sub("(\\d)\u2013(\\d)", "\\1 to \\2", text)                    # number ranges
    text = re.sub("\\s*\u2014\\s*|\\s+\u2013\\s+", ", ", text).replace(";", ",")
    return " ".join(text.split())


def subject_names(u):
    """Lowercase names a sentence may use to say who it is about (group, models, short model names)."""
    names = {u["group"], NAME_IN_TEXT.get(u["group"], u["group"])}
    for r in u["sel"].itertuples():
        names.update({r.model, r.model.replace("Claude ", "")})
        if r.doc_id in SUBJECT:
            names.add("Anthropic")
    return [n.lower() for n in names]


def hard_violation(text):
    """Wording that must not reach the site: first person, or talk about 'the passages'."""
    return bool(re.search(r"\b([Ww]e|[Oo]ur|us)\b", text) or re.search(r"\bpassages?\b", text, re.I))


def format_problems(draft, ids, names):
    """Rule breaks that can be found without a model call (length, wording, names, citations)."""
    out = []
    sents = draft["sentences"]
    if not draft["off_topic"] and not sents:
        out.append("- No sentences were returned, but off_topic is false.")
    if len(sents) > 3:
        out.append(f"- {len(sents)} sentences. The limit is 3.")
    words = sum(len(s["text"].split()) for s in sents)
    if words > MAX_WORDS:
        out.append(f"- {words} words in total. The limit is {MAX_WORDS}.")
    for s in sents:
        if re.search(r"\b([Ww]e|[Oo]ur|us)\b", s["text"]):
            out.append(f"- \"{s['text']}\" uses the first person. Write it in the third person.")
        if re.search(r"\bpassages?\b", s["text"], re.I):
            out.append(f"- \"{s['text']}\" mentions the passages. Write about the reports instead.")
        if not any(n in s["text"].lower() for n in names):
            out.append(f"- \"{s['text']}\" does not name the organisation or the model it is about.")
        bad = [c for c in s["cites"] if c not in ids]
        if bad or not s["cites"]:
            out.append(f"- \"{s['text']}\" cites {bad or 'no passages'}. Cite only ids from the list.")
    return out


def check(run, u, draft):
    """Verify each sentence against only its cited passages. Returns (sentences with flags, problems)."""
    sel, ids = u["sel"], set(u["sel"].pid)
    checked, problems = [], []
    for s in draft["sentences"]:
        cites = [c for c in dict.fromkeys(s["cites"]) if c in ids]
        if not cites:
            continue
        cited = sel[sel.pid.isin(cites)]
        try:
            v = run.call("", check_prompt(u, s["text"], cited), CHECK_SCHEMA, "check")
            ok, verified = v["supported"], v["supported"]
            if not ok:
                problems.append(f"- \"{s['text']}\" is not supported by {', '.join(cites)}: {v['problem']}")
        except CallFailed as e:                       # could not check: keep it, marked unverified
            ok, verified = True, False
            print(f"  check failed for {u['code']} {u['group']}: {e}")
        checked.append({"text": s["text"], "cites": cites, "ok": ok, "verified": verified})
    return checked, problems


def summarize(run, u, cat, is_pdf):
    """Draft, check, redraft once if needed, and keep only sentences that pass. Returns (unit, stats)."""
    ids = set(u["sel"].pid)
    stats = {"regenerated": False, "dropped": 0}
    draft = run.call(GEN_SYSTEM, gen_prompt(u, cat), GEN_SCHEMA, "gen")
    checked, problems = ([], []) if draft["off_topic"] else check(run, u, draft)
    problems = format_problems(draft, ids, subject_names(u)) + problems
    if problems and not draft["off_topic"]:
        stats["regenerated"] = True
        stats["first_draft"] = [x["text"] for x in draft["sentences"]]
        stats["problems"] = problems
        passed = [x["text"] for x in checked if x["ok"]]
        if passed:
            problems = problems + ["These sentences passed the check and can stay as they are:"] + [f'- "{t}"' for t in passed]
        draft = run.call(GEN_SYSTEM, gen_prompt(u, cat, "\n".join(problems)), GEN_SCHEMA, "gen")
        checked, _ = ([], []) if draft["off_topic"] else check(run, u, draft)
    if draft["off_topic"]:
        checked = []
    kept = [s for s in checked if s["ok"] and not hard_violation(s["text"])][:3]
    stats["dropped"] = len(draft["sentences"]) - len(kept) if not draft["off_topic"] else 0
    while len(kept) > 1 and sum(len(s["text"].split()) for s in kept) > MAX_WORDS:   # hard length limit
        kept.pop()
        stats["dropped"] += 1
    by_id = {r.pid: r for r in u["sel"].itertuples()}
    sentences = []
    for s in kept:
        cites, seen = [], set()
        for c in s["cites"]:
            r = by_id[c]
            k = (r.doc_id, int(r.page))
            if k not in seen:
                seen.add(k)
                cites.append({"model": r.model, "doc_title": r.doc_title, "page": int(r.page),
                              "url": page_link(r.url, int(r.page), is_pdf[r.doc_id])})
        sentences.append({"text": tidy(s["text"]), "verified": s["verified"], "cites": cites})
    unit = {"group": u["group"], "kind": u["kind"], "n_passages": u["n"], "n_read": len(u["sel"]),
            "off_topic": bool(draft["off_topic"]), "sentences": sentences}
    return unit, stats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="list units and use only cached responses")
    ap.add_argument("--only", default="", help="comma-separated code:group pairs, e.g. 7.2:Anthropic")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--dump", default="", help="write passages and summaries to this file for hand-checking (local only)")
    a = ap.parse_args()

    rel, tax, E, qvec, is_pdf = load()
    cats = {r.subdomain: r._asdict() for r in tax.itertuples()}
    units = build_units(rel, tax, E, qvec)
    if a.only:
        want = {tuple(x.split(":", 1)) for x in a.only.split(",")}
        units = [u for u in units if (u["code"], u["group"]) in want]
    print(f"{len(units)} units, {sum(len(u['sel']) for u in units)} passages to read, model {MODEL}")
    if not a.dry_run and not os.environ.get("ANTHROPIC_API_KEY"):
        raise SystemExit("Set ANTHROPIC_API_KEY to generate summaries (or use --dry-run).")

    run = Runner(dry=a.dry_run)

    def work(u):
        try:
            return summarize(run, u, cats[u["code"]], is_pdf)
        except CallFailed as e:
            return None, {"error": str(e)}

    with ThreadPoolExecutor(max_workers=a.workers) as pool:
        results = list(pool.map(work, units))

    summaries, failed = {}, []
    n_sent = n_drop = n_regen = n_off = n_unverified = 0
    for u, (unit, st) in zip(units, results):
        if unit is None:
            failed.append((u["code"], u["group"], st["error"]))
            continue
        summaries.setdefault(u["code"], []).append(unit)
        n_sent += len(unit["sentences"])
        n_unverified += sum(not s["verified"] for s in unit["sentences"])
        n_drop += st["dropped"]
        n_regen += st["regenerated"]
        n_off += unit["off_topic"]

    meta = {"model": MODEL, "generated_on": date.today().isoformat(), "units": sum(map(len, summaries.values())),
            **run.totals()}
    if not a.only and not failed:
        RESULT.write_text(json.dumps({"meta": meta, "summaries": summaries}, indent=1, ensure_ascii=False))
        print(f"wrote {RESULT}")
    else:
        print("partial run: outputs/topic_summaries.json not written")
    print(json.dumps(meta))
    print(f"sentences kept {n_sent} (unverified {n_unverified}), dropped {n_drop}, units regenerated {n_regen}, "
          f"off_topic {n_off}, fresh API calls this run {run.fresh}")
    for f in failed:
        print("FAILED", *f)

    if a.dump:
        with open(a.dump, "w") as fh:
            for u, (unit, st) in zip(units, results):
                fh.write(f"\n{'=' * 100}\n{u['code']} {cats[u['code']]['name']} | {u['group']} | {u['n']} passages\n")
                fh.write(json.dumps(st) + "\n")
                if unit:
                    if unit["off_topic"]:
                        fh.write("OFF TOPIC\n")
                    for s in unit["sentences"]:
                        fh.write(f"  >> {s['text']}  [{'; '.join(c['model'] + ' p.' + str(c['page']) for c in s['cites'])}]\n")
                fh.write("\n" + render(u["sel"]) + "\n")
        print(f"dump written to {a.dump}")


if __name__ == "__main__":
    main()
