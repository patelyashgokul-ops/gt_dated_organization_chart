import { expect, test } from "@odoo/hoot";
import { animationFrame } from "@odoo/hoot-mock";
import { contains, mountWithCleanup } from "@web/../tests/web_test_helpers";
import { indexProjection, layout } from "@gt_dated_organization_chart/graph";
import { Workspace } from "@gt_dated_organization_chart/workspace";

import { defineMailModels } from "@mail/../tests/mail_test_helpers";

defineMailModels();

function sample(count = 3) {
    const nodes = Array.from({ length: count }, (_, i) => ({
        id: i + 1, name: i ? "Person " + i : '<em>"Δ"</em>', department: i ? "Sales" : "Office",
    }));
    const edges = Object.fromEntries(nodes.map(n => [n.id, n.id === 1 ? null : n.id - 1]));
    return {
        name: "Sample", company: "Test", state: "archived", nodes,
        dates: [], baseline_date: "2026-01-01", preview_date: "2026-01-01",
        baseline_managers: edges, projected_managers: { ...edges },
        baseline_unavailable: [], projected_unavailable: [], allowed_root_ids: [1],
        changed_ids: [], effective: {}, direct_reports_before: {}, direct_reports_after: {},
        drift: { stale: true }, summary: { employees: count }, findings: [], baseline_findings: [],
    };
}

async function mount(data) {
    class TestAction extends Workspace {
        setup() {
            super.setup();
            this.orm = { call: async () => data };
        }
    }
    const app = await mountWithCleanup(TestAction, { props: { action: { params: { plan_id: 1 } } } });
    await animationFrame();
    return app;
}

test("deep chain stays shallow and search reveals each ancestor once", () => {
    for (const size of [500, 1000, 20000]) {
        const people = indexProjection(sample(size));
        const draw = filtered => layout(people, "projected", new Set([size]), filtered, new Map())[0];
        expect(draw(false).cards.length).toBe(2);
        expect(draw(true).cards.length).toBe(size);
    }
});

test("separate roots, missing, unavailable, self and circular components", async () => {
    const data = sample(10);
    data.allowed_root_ids.push(2);
    data.projected_managers = { 1: null, 2: null, 3: null, 4: null, 5: 5, 6: 7, 7: 6, 8: 9, 9: 10, 10: 8 };
    data.projected_unavailable = [4];
    data.findings = [
        ["MISSING_MANAGER", [3]], ["MANAGER_UNAVAILABLE", [4]], ["SELF_REPORTING", [5]],
        ["CIRCULAR_REPORTING", [6, 7]], ["CIRCULAR_REPORTING", [8, 9, 10]],
    ].map(([code, ids]) => ({ code, employee_ids: ids, labels: ids.map(i => data.nodes[i-1].name) }));
    await mount(data);
    expect(".gt_card").toHaveCount(10);
    expect(".gt_invalid").toHaveCount(8);
    expect(".gt_issue").toHaveCount(5);
    expect(".gt_person em").toHaveCount(0);
    expect(".gt_person b:first").toHaveText('<em>"Δ"</em>');
    expect(".alert-warning").toHaveCount(1);
    await contains(".gt_issue button:first").click();
    expect(".gt_detail h4").toHaveText("Person 2");
});

test("stale results, server failure, permission loss and retry", async () => {
    const app = await mount(sample());
    let resolve;
    app.orm.call = () => new Promise(done => resolve = done);
    const old = app.load("2026-01-02");
    app.orm.call = async () => ({ ...sample(), preview_date: "2026-01-03" });
    await app.load("2026-01-03");
    resolve(sample());
    await old;
    expect(app.s.date).toBe("2026-01-03");
    for (const name of ["ServerError", "odoo.exceptions.AccessError"]) {
        app.orm.call = async () => { throw { data: { name } }; };
        await app.load();
        await animationFrame();
        expect(".alert-danger").toHaveCount(1);
        expect(".gt_card").toHaveCount(0);
        expect(app.s.data).toBe(null);
        app.orm.call = async () => sample();
        await contains(".alert-danger button").click();
        expect(".gt_card").toHaveCount(3);
    }
});

test("empty capture", async () => {
    await mount(sample(0));
    expect(".alert-info").toHaveText("No active employees were captured.");
});
test("filter context, comparison, branch controls and review visibility", async () => {
    const data = sample();
    data.changed_ids = [3];
    data.projected_managers[3] = 1;
    data.state = "reviewed";
    await mount(data);
    expect(".gt_card").toHaveCount(3);
    expect(".gt_org header .btn-primary").toHaveCount(0);
    await contains(".gt_branch:first").click();
    expect(".gt_card").toHaveCount(1);
    await contains(".gt_controls input[type=checkbox]:first").click();
    expect(".gt_card").toHaveCount(2);
    await contains(".gt_controls .btn-group button:last").click();
    expect(".gt_card").toHaveCount(5);
    expect("tbody tr").toHaveCount(1);
    await contains(".gt_controls input[type=search]").edit("PeRsOn 2");
    expect(".gt_detail h4").toHaveText("Person 2");
    await contains(".gt_controls input[type=search]").edit("nobody");
    expect(".gt_card").toHaveCount(0);
});

