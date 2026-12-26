import { Component, onMounted, onWillDestroy, proxy, signal, t, useProps } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { _t } from "@web/core/l10n/translation";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";
import { ancestors, indexProjection, issueLabels, layout } from "./graph";

const model = "gt.org.plan";
const defaults = { query: "", department: "", changed: false, issues: false, selected: null };

export class OrganizationTree extends Component {
    static template = "gt_dated_organization_chart.Tree";
    props = useProps({
        tree: t.object(), selected: t.any(), toggle: t.function(), select: t.function(),
    });
}

export class Workspace extends Component {
    static template = "gt_dated_organization_chart.Workspace";
    static components = { OrganizationTree };
    props = useProps(standardActionServiceProps);
    root = signal.ref();
    labels = issueLabels;
    serial = 0;
    modes = { baseline: _t("Baseline"), projected: _t("Projected"), compare: _t("Compare") };
    states = { draft: _t("Draft"), reviewed: _t("Reviewed"), archived: _t("Archived") };

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notify = useService("notification");
        this.s = proxy({ ...defaults, mode: "projected", loading: true, busy: false,
            error: "", data: null, date: "", view: null });
        onMounted(() => {
            this.load();
            const resize = new ResizeObserver(() => this.center(false));
            resize.observe(this.root());
            this.resize = resize;
        });
        onWillDestroy(() => {
            this.serial++;
            this.resize?.disconnect();
            cancelAnimationFrame(this.frame);
        });
    }

    get planId() {
        return this.props.action.params.plan_id;
    }

    back() {
        this.action.restore();
    }

    async load(day = null, validate = false, locate = null, review = false) {
        const s = this.s;
        if (s.busy) {
            return;
        }
        const id = this.planId;
        const request = ++this.serial;
        if (this.loadedId !== id) {
            Object.assign(s, defaults, { data: null, view: null });
            this.loadedId = id;
        }
        const current = () => request === this.serial && id === this.planId;
        Object.assign(s, { loading: true, error: "", date: day || "", busy: review || validate });
        try {
            if (review) {
                await this.orm.call(model, "action_review", [[id], s.data.revision]);
                if (!current()) {
                    return;
                }
                this.notify.add(_t("Reviewed. Actual reporting lines remain unchanged."), { type: "success" });
            }
            const data = await this.orm.call(model, "get_workspace", [[id], day, validate]);
            if (!current()) {
                return;
            }
            s.data = data;
            s.date = data.preview_date || "";
            if (data.nodes) {
                this.people = indexProjection(data);
                this.departments = [...new Set(data.nodes.map(n => n.department).filter(Boolean))].sort();
                this.reset();
                if (locate) {
                    this.showIssue(locate);
                }
            }
        } catch (error) {
            if (current()) {
                this.people = null;
                this.rows = [];
                this.matches = new Set();
                this.departments = [];
                Object.assign(s, defaults, { data: null, view: null });
                const name = error.data?.name || "";
                s.error = /AccessError|MissingError|AccessDenied/.test(name)
                    ? _t("This plan is unavailable or access has changed.")
                    : review ? _t("Review could not be confirmed. Reload and validate the latest plan, state and baseline.")
                    : _t("Projection and baseline status unavailable. Check your connection and retry.");
            }
        } finally {
            if (current()) {
                s.loading = s.busy = false;
            }
        }
    }

    get shortcuts() {
        const { dates, baseline_date: baseline } = this.s.data;
        const day = this.s.date;
        return [
            [_t("Baseline Date"), baseline], [_t("First Change Date"), dates[0]],
            [_t("Previous Change Date"), dates.filter(d => d < day).at(-1)],
            [_t("Next Change Date"), dates.find(d => d > day)],
            [_t("Last Change Date"), dates.at(-1)],
        ].filter(([, d]) => d && d !== day);
    }

    changeDate(ev) {
        const input = ev.target;
        if (!input.value || !input.checkValidity()) {
            input.value = this.s.date;
            this.notify.add(_t("Choose the baseline date or later."), { type: "warning" });
        } else {
            this.load(input.value);
        }
    }

    switchMode(mode) {
        this.s.mode = mode;
        this.draw();
        this.center(false);
    }

    showIssue(id) {
        if (this.s.mode === "baseline") {
            this.s.mode = "projected";
        }
        this.locate(id);
    }

    more() {
        this.s.limit += 50;
    }

    update(key, value) {
        this.s[key] = value;
        this.filter();
    }

    reset() {
        Object.assign(this.s, defaults);
        this.filter();
    }

    filter() {
        const s = this.s;
        const q = s.query.trim().toLocaleLowerCase();
        this.filtered = Boolean(q || s.department || s.changed || s.issues);
        this.rows = [...this.people.values()].filter(n =>
            (!q || n.name.toLocaleLowerCase().includes(q)) &&
            (!s.department || n.department === s.department) &&
            (!s.changed || n.changed) && (!s.issues || n.projected.issue));
        this.matches = new Set(this.rows.map(n => n.id));
        this.toggles = { baseline: new Map(), projected: new Map() };
        s.selected = q && this.rows.length ? this.rows[0].id : null;
        s.limit = 50;
        this.draw();
        this.center(false);
    }

    draw() {
        const s = this.s;
        const sides = s.mode === "compare" ? ["baseline", "projected"] : [s.mode];
        s.view = {
            rows: this.rows,
            trees: sides.map(side => ({
                side, date: side === "baseline" ? s.data.baseline_date : s.date,
                groups: layout(this.people, side, this.matches, this.filtered, this.toggles[side]),

            })),
        };
    }

    toggle(side, item) {
        this.toggles[side].set(item.n.id, !item.open);
        this.draw();
    }

    locate(id) {
        const s = this.s;
        if (!this.matches.has(id)) {
            this.reset();
        }
        s.selected = id;
        for (const side of ["baseline", "projected"]) {
            for (const parent of ancestors(this.people, side, [id])) {
                if (parent !== id) {
                    this.toggles[side].set(parent, true);
                }
            }
        }
        this.draw();
        this.center(true);
    }

    center(scroll) {
        cancelAnimationFrame(this.frame);
        // OWL commits the new tree on an animation frame. Measure after that patch.
        this.frame = requestAnimationFrame(() => {
            this.frame = requestAnimationFrame(() => this.position(scroll));
        });
    }

    position(scroll) {
        const root = this.root();
        if (!root) {
            return;
        }
        for (const box of root.querySelectorAll(".gt_canvas")) {
            const target = box.querySelector(".gt_selected") || box.querySelector(".gt_card");
            if (target) {
                box.scrollLeft += target.getBoundingClientRect().left - box.getBoundingClientRect().left
                    - (box.clientWidth - target.offsetWidth) / 2;
                box.scrollTop += target.getBoundingClientRect().top - box.getBoundingClientRect().top
                    - (box.clientHeight - target.offsetHeight) / 2;
            }
        }
        if (scroll) {
            root.querySelector(".gt_selected")?.scrollIntoView({ block: "nearest", inline: "nearest" });
        }
    }
}

registry.category("actions").add("gt_dated_organization_chart.workspace", Workspace);
