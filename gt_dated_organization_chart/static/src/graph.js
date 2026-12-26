import { _t } from "@web/core/l10n/translation";

export const issueLabels = {
    MISSING_MANAGER: _t("Missing Manager"),
    MANAGER_UNAVAILABLE: _t("Manager Unavailable"),
    SELF_REPORTING: _t("Self Reporting"),
    CIRCULAR_REPORTING: _t("Circular Reporting"),
};

export function indexProjection(data) {
    const changed = new Set(data.changed_ids);
    const roots = new Set(data.allowed_root_ids);
    const people = new Map(data.nodes.map(n => [n.id, {
        ...n, changed: changed.has(n.id), root: roots.has(n.id),
        before: data.direct_reports_before[n.id], after: data.direct_reports_after[n.id],
        initials: n.name.trim().split(/\s+/).slice(0, 2).map(w => [...w][0]).join(""),
    }]));
    for (const side of ["baseline", "projected"]) {
        const errors = new Map();
        for (const finding of side === "baseline" ? data.baseline_findings : data.findings) {
            for (const id of finding.employee_ids) {
                errors.set(id, finding);
            }
        }
        const missing = new Set(data[side + "_unavailable"]);
        for (const n of people.values()) {
            const manager = data[side + "_managers"][n.id];
            const issue = errors.get(n.id);
            // Keep the original edge for inspection. Only draw edges outside invalid sets.
            n[side] = {
                manager, issue, label: issue && issueLabels[issue.code],
                parent: issue ? null : manager,
                name: missing.has(n.id) ? _t("Manager Unavailable") :
                    people.get(manager)?.name || (n.root ? _t("Organization root") : _t("Unassigned")),
                reports: side === "baseline" ? n.before : n.after,
            };
        }
    }
    for (const n of people.values()) {
        n.delta = n.after - n.before;
        n.status = n.projected.issue ? n.projected.label :
            !n.changed ? _t("Unchanged") : !n.projected.manager ? _t("Manager Removed") :
            !n.baseline.manager ? _t("Manager Assigned") : _t("Manager Changed");
    }
    return people;
}

export function ancestors(people, side, ids) {
    const keep = new Set();
    for (let id of ids) {
        while (people.has(id) && !keep.has(id)) {
            keep.add(id);
            id = people.get(id)[side].parent;
        }
    }
    return keep;
}

// Flat output bounds DOM nesting even when a search reveals thousands of ancestors.
export function layout(people, side, matches, filtered, toggles) {
    const keep = filtered ? ancestors(people, side, matches) : null;
    const children = new Map();
    const groups = [[], []];
    for (const n of people.values()) {
        if (keep && !keep.has(n.id)) {
            continue;
        }
        const { parent, issue } = n[side];
        if (parent) {
            if (!children.has(parent)) {
                children.set(parent, []);
            }
            children.get(parent).push(n);
        } else {
            groups[Number(Boolean(issue))].push(n);
        }
    }
    const seen = new Set();
    return groups.map((roots, unresolved) => {
        const stack = roots.map(n => ({ n, depth: 0 })).reverse();
        const cards = [];
        let width = 0;
        let height = 0;
        while (stack.length) {
            const item = stack.pop();
            const { n, depth } = item;
            if (seen.has(n.id)) {
                continue;
            }
            seen.add(n.id);
            const reports = children.get(n.id) || [];
            item.count = reports.length;
            item.open = toggles.get(n.id) ?? (filtered || depth < (people.size > 50 ? 1 : 2));
            item.children = item.open ? reports.map(child => ({ n: child, depth: depth + 1 })) : [];
            stack.push(...item.children.slice().reverse());
            if (!item.children.length) {
                item.x = width + 100;
                width += 200;
            }
            item.y = depth * 174;
            height = Math.max(height, item.y + 150);
            cards.push(item);
        }
        for (let i = cards.length - 1; i >= 0; i--) {
            const item = cards[i];
            const kids = item.children;
            if (kids.length) {
                const left = kids[0].x;
                const right = kids.at(-1).x;
                item.x = (left + right) / 2;
                item.bar = `left:${left}px;top:${item.y + 158}px;width:${right - left + 1}px`;
            }
            item.style = `left:${item.x - 92}px;top:${item.y}px`;
        }
        return { unresolved, cards, style: `width:${width}px;height:${height}px` };
    });
}
