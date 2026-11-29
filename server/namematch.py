"""Deterministic Indian name comparison: honorifics, relation markers, initials, order, Devanagari, common spelling variants.
Returns a feature breakdown, never a yes/no identity decision (the Investigator weighs it with DOB, mobile and registries)."""
import re, unicodedata

HONORIFICS = {"SHRI", "SHREE", "SRI", "SMT", "KUM", "KUMARI", "MR", "MRS", "MS", "DR", "MD", "MOHD"}
RELATION = {"S/O", "D/O", "W/O", "C/O", "SO", "DO", "WO"}
DEVA = {"लक्ष्मी": "LAKSHMI", "सुनीता": "SUNITA", "रमेश": "RAMESH", "गुप्ता": "GUPTA", "पाटील": "PATIL", "शर्मा": "SHARMA"}
VARIANTS = [("LAXMI", "LAKSHMI"), ("MOHAMMAD", "MOHD"), ("MOHAMMED", "MOHD"), ("JYOTHI", "JYOTI"), ("SATYANARAYANA", "SATYANARAYAN")]


def _clean(name):
    s = name.strip()
    for d, l in DEVA.items():
        s = s.replace(d, l)
    s = unicodedata.normalize("NFKD", s).upper()
    s = re.sub(r"[^A-Z/ ]", " ", s)
    toks, rel, after = [], False, []
    for t in s.split():
        if t in RELATION:
            rel = True
            continue
        if t in HONORIFICS:
            continue
        for a, b in VARIANTS:
            if t == a:
                t = b
        (after if rel else toks).append(t)
    if after and len(after) >= 2:      # "X S/O FATHER NAME SURNAME": drop the father's name, keep the shared surname
        toks.append(after[-1])
    return toks, rel


def jaro_winkler(a, b):
    if a == b:
        return 1.0
    la, lb = len(a), len(b)
    if not la or not lb:
        return 0.0
    md = max(la, lb) // 2 - 1
    ma, mb = [False] * la, [False] * lb
    m = 0
    for i in range(la):
        for j in range(max(0, i - md), min(lb, i + md + 1)):
            if not mb[j] and a[i] == b[j]:
                ma[i] = mb[j] = True
                m += 1
                break
    if not m:
        return 0.0
    t, k = 0, 0
    for i in range(la):
        if ma[i]:
            while not mb[k]:
                k += 1
            t += a[i] != b[k]
            k += 1
    j = (m / la + m / lb + (m - t / 2) / m) / 3
    p = 0
    while p < min(4, la, lb) and a[p] == b[p]:
        p += 1
    return j + p * 0.1 * (1 - j)


def compare(name_a, name_b):
    ta, ra = _clean(name_a)
    tb, rb = _clean(name_b)
    feats = {"tokens_a": ta, "tokens_b": tb, "relation_marker_dropped": ra or rb}
    if not ta or not tb:
        return {**feats, "score": 0.0, "pattern": "empty"}
    given_a, given_b, sur_a, sur_b = ta[0], tb[0], ta[-1], tb[-1]
    initials = (len(given_a) == 1 and given_b.startswith(given_a)) or (len(given_b) == 1 and given_a.startswith(given_b))
    given_sim = 1.0 if initials else jaro_winkler(given_a, given_b)
    sur_sim = jaro_winkler(sur_a, sur_b)
    order_swap = set(ta) == set(tb) and ta != tb
    feats.update(given_similarity=round(given_sim, 3), surname_similarity=round(sur_sim, 3), initials_used=initials, order_swapped=order_swap)
    if initials and sur_sim >= .97:
        pattern, score = "initials", 0.9
    elif order_swap or (given_sim >= .97 and sur_sim >= .97):
        pattern, score = "same_tokens", 0.97
    elif given_sim >= .97 and sur_sim < .8:
        pattern, score = "surname_differs", 0.55
    elif sur_sim >= .97 and given_sim < .97:
        pattern, score = "given_name_differs", 0.25
    else:
        pattern, score = "partial", round((given_sim + sur_sim) / 2 * 0.8, 3)
    return {**feats, "pattern": pattern, "score": score}
