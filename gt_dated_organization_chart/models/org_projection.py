"""Pure graph operations. Keys are snapshot IDs, never live employee IDs."""
from collections import Counter
from itertools import groupby
from operator import itemgetter


def boundaries(baseline, unavailable, changes):
    managers = baseline.copy()
    unresolved = set(unavailable)
    for day, batch in groupby(sorted(changes), key=itemgetter(0)):
        for _, employee, manager in batch:
            managers[employee] = manager
            unresolved.discard(employee)
        yield day, managers, unresolved


def issues(managers, unavailable, allowed):
    """Each walk terminates at a root, a completed path or a back edge."""
    done = set()
    for start in managers:
        if start in done:
            continue
        path, positions = [], {}
        node = start
        while node is not None and node not in done:
            if node in positions:
                cycle = path[positions[node]:]
                yield ("SELF_REPORTING" if len(cycle) == 1 else "CIRCULAR_REPORTING"), cycle
                break
            positions[node] = len(path)
            path.append(node)
            if node in unavailable:
                yield "MANAGER_UNAVAILABLE", [node]
            elif managers[node] is None and node not in allowed:
                yield "MISSING_MANAGER", [node]
            node = managers[node]
        done.update(path)


def project(baseline_date, preview_date, baseline, unavailable, allowed, changes):
    if preview_date < baseline_date:
        raise ValueError("Preview precedes capture")
    managers, unresolved = baseline.copy(), set(unavailable)
    # No intermediate state is observed during preview. Only review needs
    # to traverse the graph at every boundary.
    for day, employee, manager in sorted(changes):
        if day > preview_date:
            break
        managers[employee] = manager
        unresolved.discard(employee)
    baseline_findings = list(issues(baseline, unavailable, allowed))
    findings = list(issues(managers, unresolved, allowed))

    def counts(edges, errors):
        # Exclude invalid outgoing edges. Valid reports to an affected manager still count.
        invalid = {i for _, members in errors for i in members}
        return Counter(m for i, m in edges.items() if m is not None and i not in invalid)

    before, after = counts(baseline, baseline_findings), counts(managers, findings)
    changed = [k for k in baseline if baseline[k] != managers[k]
               or (k in unavailable) != (k in unresolved)]
    roots = [k for k, v in managers.items() if v is None and k not in unresolved]
    return {
        "baseline_findings": baseline_findings,
        "baseline_date": baseline_date.isoformat(),
        "preview_date": preview_date.isoformat(),
        "baseline_managers": baseline,
        "projected_managers": managers,
        "baseline_unavailable": sorted(unavailable),
        "projected_unavailable": sorted(unresolved),
        "changed_ids": changed,
        "direct_reports_before": {k: before[k] for k in baseline},
        "direct_reports_after": {k: after[k] for k in baseline},
        "root_ids": roots,
        "allowed_root_ids": sorted(allowed),
        "findings": findings,
        "summary": {"employees": len(baseline), "changed": len(changed),
                    "roots": len(roots), "issues": len(findings)},
    }
