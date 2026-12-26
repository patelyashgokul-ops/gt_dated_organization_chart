{
    "name": "Dated Organization Chart",
    "summary": "Compare captured reporting lines with effective-dated organization plans",
    "version": "20.0.1.0.0",
    "category": "Human Resources",
    "author": "Golok Technology",
    "support": "patelyash.gokul@gmail.com",
    "license": "OPL-1",
    "price": 49.0,
    "currency": "USD",
    "depends": ["hr", "mail", "web"],
    "data": [
        "security/ir.access.csv",
        "views/org_plan_views.xml",
        "views/org_plan_menus.xml",
    ],
    "assets": {
        "web.assets_backend": ["gt_dated_organization_chart/static/src/**/*"],
        "web.assets_unit_tests": ["gt_dated_organization_chart/static/tests/**/*"],
    },
    "application": True,
    "installable": True,
}
