"""A project as the page gets it: the texts stored in it in the request's language."""


from . import clock, i18n
from .i18n import localize


def _why(items):
    """Candidate photos with their «why» chips and their warning in the request's language."""
    for x in items or []:
        if isinstance(x, dict):
            if x.get("why"):
                x["why"] = [localize(w) for w in x["why"]]
            if x.get("sensitive"):
                x["sensitive"] = i18n.words(x["sensitive"])
    return items


def _plan_out(pl):
    if not pl:
        return pl
    return {**pl, "boundaries": [{**b, "reason": localize(b.get("reason"))} for b in pl.get("boundaries") or []]}


def _warnings(job):
    got = job.get("warnings", job.get("warning"))  # `warning`: a single text, as it was stored for a while
    return [localize(w) for w in ([got] if isinstance(got, str) else got or [])]


def reply(p):
    """A project as the page gets it: the texts stored in it (the «why» of each photo, job errors, transition
    reasons) in the request's language. A copy: the stored project is not touched."""
    q = dict(p)
    q["slots"] = [{**s, "why": {a: [localize(w) for w in ws] for a, ws in s["why"].items()}} if s.get("why") else s
                  for s in p.get("slots") or []]
    q["jobs"] = {k: {**j, "error": localize(j.get("error")), "where": localize(j.get("where")), "warnings": _warnings(j),
                     **{t: clock.aware(j[t]) for t in ("started", "finished") if t in j}}
                 for k, j in (p.get("jobs") or {}).items()}
    for k in ("created", "updated"):
        if p.get(k):
            q[k] = clock.aware(p[k])
    for k in ("renders", "exports"):
        if p.get(k):
            q[k] = [{**x, "created": clock.aware(x.get("created"))} for x in p[k]]
    if p.get("frozen"):
        q["frozen"] = {**p["frozen"], "at": clock.aware(p["frozen"].get("at"))}
    if p.get("plan"):
        q["plan"] = _plan_out(p["plan"])
    if isinstance(p.get("history"), dict):
        q["history"] = {k: localize(v) for k, v in p["history"].items()}
    if p.get("prep") and p["prep"].get("error"):
        q["prep"] = {**p["prep"], "error": localize(p["prep"]["error"])}
    return q
