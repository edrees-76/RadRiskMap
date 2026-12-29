"""Administrator settings: automatic lock and the risk-scoring weights (with approval record)."""
from __future__ import annotations

import json
from dataclasses import asdict

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (QDialogButtonBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                               QPushButton, QSpinBox, QTabWidget, QVBoxLayout, QWidget)

from ..core.model import is_ranked
from ..core.risk import LEVELS, RiskConfig, assess
from .database_place import PlacePage
from .forms import Field, FormScroll, field_grid, field_label, form_card, form_layout
from .i18n import counted, enum, level, tr
from .pages import heading_label, muted_label, scaled
from .widgets import DateField, ResizableDialog, SpinBox, inputs_ok, may_save
from .idle_lock import DEFAULT_MINUTES, SETTING_KEY, lock_minutes
from .incident_dialogs import CONTACTS_KEY, contacts

CONFIG_KEY = "risk_config"
APPROVAL_KEY = "method_approval"
CALLS = 8  # telephone numbers for emergencies


def load_config(db, legacy_path=None) -> RiskConfig:
    """Weights kept in the (encrypted) database; an old risk_config.json is read once."""
    text = db.get_setting(CONFIG_KEY)
    if text:
        return RiskConfig.from_json(text)
    if legacy_path is not None and legacy_path.exists():
        return RiskConfig.load(legacy_path)
    return RiskConfig()


def load_approval(db) -> dict:
    try:
        return json.loads(db.get_setting(APPROVAL_KEY) or "{}")
    except ValueError:
        return {}


def _spin(value: int, lo: int = -3, hi: int = 5) -> QSpinBox:
    sb = SpinBox()
    sb.setLayoutDirection(Qt.LeftToRight)  # "-1", not "1-", in the Arabic interface
    sb.setRange(lo, hi)
    sb.setValue(int(value))
    return sb


def _spin_row(group: str, items) -> QVBoxLayout:
    """Numbers side by side, each under its name, with the name of the group above them."""
    lay = QVBoxLayout()
    lay.setSpacing(4)
    if group:
        lay.addWidget(QLabel(group.rstrip(":")))
    for name, sb in items:
        sb.setAccessibleName(f"{group} {name}".strip())
    lay.addLayout(field_grid([[(Field(name, sb), 1) for name, sb in items]], len(items)))
    return lay


def _line(name: str, sb: QSpinBox) -> QHBoxLayout:
    """One number after its description."""
    lay = QHBoxLayout()
    label = QLabel(name.rstrip(": +"))
    label.setBuddy(sb)
    label.setWordWrap(True)
    sb.setAccessibleName(label.text())
    sb.setFixedWidth(scaled(110))
    lay.addWidget(label, 1)
    lay.addWidget(sb)
    return lay


class SettingsDialog(ResizableDialog):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.saved_config: RiskConfig | None = None
        self.setWindowTitle(tr("act_settings").replace("&", "").rstrip("."))
        self.resize(scaled(860), scaled(690))
        lay = form_layout(self, self.windowTitle())
        tabs = QTabWidget()
        tabs.setObjectName("FormTabs")
        lay.addWidget(tabs, 1)

        # ------------------------------------------------------------ security
        sec = QWidget()
        sl = QVBoxLayout(sec)
        sl.setContentsMargins(0, 12, 0, 0)
        card, box = form_card()
        self.lock = _spin(lock_minutes(window.db), 0, 240)
        self.lock.setSuffix(" " + tr("unit_minutes"))
        box.addLayout(_line(tr("f_auto_lock"), self.lock))
        box.addWidget(muted_label(tr("auto_lock_hint", n=counted(DEFAULT_MINUTES, "minute"))))
        sl.addWidget(card)
        sl.addStretch()
        tabs.addTab(sec, tr("tab_security"))

        # ------------------------------------------------------------ weights
        cfg = window.cfg
        body = QWidget()
        wl = QVBoxLayout(body)
        wl.setContentsMargins(0, 12, 6, 0)
        wl.setSpacing(12)
        wl.addWidget(muted_label(tr("weights_intro")))

        card, box = form_card()
        box.addWidget(heading_label(tr("w_consequence")))
        self.cat = {k: _spin(cfg.category_consequence[k], 1, 5) for k in ("1", "2", "3", "4", "5")}
        self.setting = {k: _spin(cfg.setting_modifier.get(k, 0)) for k in ("urban", "suburban", "rural", "remote")}
        self.dispersible = _spin(cfg.dispersible_modifier)
        box.addLayout(_spin_row("", [(tr("w_cat", n=k), sb) for k, sb in self.cat.items()]))
        box.addLayout(_spin_row(tr("f_setting"), [(enum(k), sb) for k, sb in self.setting.items()]))
        box.addLayout(_line(tr("w_dispersible"), self.dispersible))
        wl.addWidget(card)

        card, box = form_card()
        box.addWidget(heading_label(tr("w_likelihood")))
        self.security = {k: _spin(cfg.security_base.get(k, 3), 1, 5) for k in ("adequate", "partial", "inadequate")}
        self.threat = {k: _spin(cfg.threat_modifier.get(k, 0)) for k in ("low", "medium", "high")}
        self.mobile = _spin(cfg.mobile_modifier)
        self.incident = _spin(cfg.incident_modifier)
        box.addLayout(_spin_row(tr("f_security"), [(enum(k), sb) for k, sb in self.security.items()]))
        box.addLayout(_spin_row(tr("f_threat"), [(enum(k), sb) for k, sb in self.threat.items()]))
        box.addLayout(_line(tr("w_mobile"), self.mobile))
        box.addLayout(_line(tr("w_incident"), self.incident))
        wl.addWidget(card)

        card, box = form_card()
        box.addWidget(heading_label(tr("w_thresholds")))
        self.thr = [_spin(v, 2, 10) for v in cfg.thresholds]
        box.addLayout(_spin_row("", [(f"{level(name)} ≥", sb) for name, sb in zip(LEVELS[1:], self.thr, strict=True)]))
        wl.addWidget(card)

        appr = load_approval(window.db)
        card, box = form_card()
        box.addWidget(heading_label(tr("w_approval")))
        self.appr_ref = QLineEdit(appr.get("ref", ""))
        self.appr_by = QLineEdit(appr.get("by", ""))
        self.appr_date = DateField()
        d = QDate.fromString(appr.get("date", ""), "yyyy-MM-dd")
        self.appr_date.setDate(d if d.isValid() else QDate.currentDate())
        box.addLayout(field_grid([[(Field(tr("f_appr_ref"), self.appr_ref), 1), (Field(tr("f_appr_by"), self.appr_by), 1),
                                   (Field(tr("f_appr_date"), self.appr_date), 1)]], 3))
        wl.addWidget(card)

        self.preview = QLabel()
        self.preview.setWordWrap(True)
        card, box = form_card()
        box.addWidget(self.preview)
        row = QHBoxLayout()
        reset = QPushButton(tr("btn_defaults"))
        reset.setAutoDefault(False)
        reset.clicked.connect(self._defaults)
        row.addWidget(reset)
        row.addStretch()
        box.addLayout(row)
        wl.addWidget(card)
        tabs.addTab(FormScroll(body), tr("tab_weights"))

        # ------------------------------------------------------------ inspection plan
        from .plan_dialog import load_plan_config
        pc = load_plan_config(window.db)
        self.plan_start = pc
        page = QWidget()
        pl = QVBoxLayout(page)
        pl.setContentsMargins(0, 12, 0, 0)
        pl.setSpacing(12)
        card, box = form_card()
        box.addWidget(heading_label(tr("plan_months_title")))
        self.plan_months = {lv: _spin(pc.months[lv], 1, 60) for lv in reversed(LEVELS)}
        self.plan_unranked = _spin(pc.unranked_months, 1, 60)
        box.addLayout(_spin_row("", [(level(lv), sb) for lv, sb in self.plan_months.items()]))
        box.addLayout(_line(tr("plan_unranked"), self.plan_unranked))
        pl.addWidget(card)
        card, box = form_card()
        box.addWidget(heading_label(tr("plan_caps_title")))
        self.plan_caps = {k: _spin(v, 1, 60) for k, v in pc.max_months.items()}
        for k, sb in self.plan_caps.items():
            box.addLayout(_line(tr(f"plan_cap_{k}"), sb))
        pl.addWidget(card)
        pl.addWidget(muted_label(tr("plan_hint")))
        pl.addStretch()
        tabs.addTab(page, tr("tab_plan"))

        # ------------------------------------------------------------ emergency
        page = QWidget()
        pl = QVBoxLayout(page)
        pl.setContentsMargins(0, 12, 0, 0)
        card, box = form_card()
        box.addWidget(heading_label(tr("f_calls")))
        box.addWidget(muted_label(tr("calls_hint")))
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(6)
        grid.setColumnStretch(0, 3)
        grid.setColumnStretch(1, 2)
        for c, key in enumerate(("calls_who", "calls_number")):
            grid.addWidget(field_label(tr(key)), 0, c)
        self.calls = []
        for r, (name, number) in enumerate([*contacts(window.db), *[("", "")] * CALLS][:CALLS], 1):
            row = QLineEdit(name), QLineEdit(number)
            row[1].setLayoutDirection(Qt.LeftToRight)  # "+218 21 ..." keeps the order of its parts
            for c, key in enumerate(("calls_who", "calls_number")):
                row[c].setAccessibleName(f"{tr(key)} {r}")
                grid.addWidget(row[c], r, c)
            self.calls.append(row)
        box.addLayout(grid)
        pl.addWidget(card)
        pl.addStretch()
        tabs.addTab(page, tr("tab_calls"))

        # ------------------------------------------------------------ place of the database
        self.place = PlacePage(window)
        tabs.addTab(self.place, tr("tab_place"))

        for sb in self._spins():
            sb.valueChanged.connect(self._update_preview)
        self._update_preview()

        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    # ------------------------------------------------------------------ helpers
    def _spins(self):
        return [*self.cat.values(), *self.setting.values(), self.dispersible, *self.security.values(),
                *self.threat.values(), self.mobile, self.incident, *self.thr]

    def plan_config(self):
        from ..core.plan import PlanConfig
        return PlanConfig(months={k: sb.value() for k, sb in self.plan_months.items()},
                          unranked_months=self.plan_unranked.value(),
                          max_months={k: sb.value() for k, sb in self.plan_caps.items()})

    def config(self) -> RiskConfig:
        return RiskConfig(
            category_consequence={k: sb.value() for k, sb in self.cat.items()},
            setting_modifier={k: sb.value() for k, sb in self.setting.items()},
            dispersible_modifier=self.dispersible.value(),
            security_base={k: sb.value() for k, sb in self.security.items()},
            threat_modifier={k: sb.value() for k, sb in self.threat.items()},
            mobile_modifier=self.mobile.value(), incident_modifier=self.incident.value(),
            thresholds=[sb.value() for sb in self.thr])

    def _defaults(self) -> None:
        d = RiskConfig()
        for k, sb in self.cat.items():
            sb.setValue(d.category_consequence[k])
        for k, sb in self.setting.items():
            sb.setValue(d.setting_modifier[k])
        self.dispersible.setValue(d.dispersible_modifier)
        for k, sb in self.security.items():
            sb.setValue(d.security_base[k])
        for k, sb in self.threat.items():
            sb.setValue(d.threat_modifier[k])
        self.mobile.setValue(d.mobile_modifier)
        self.incident.setValue(d.incident_modifier)
        for sb, v in zip(self.thr, d.thresholds, strict=True):
            sb.setValue(v)
        from ..core.plan import PlanConfig
        p = PlanConfig()
        for k, sb in self.plan_months.items():
            sb.setValue(p.months[k])
        self.plan_unranked.setValue(p.unranked_months)
        for k, sb in self.plan_caps.items():
            sb.setValue(p.max_months[k])

    def _update_preview(self, *_) -> None:
        cfg = self.config()
        if not (cfg.thresholds[0] < cfg.thresholds[1] < cfg.thresholds[2]):
            self.preview.setText(tr("err_thresholds"))
            return
        facs = [f for f, _ in self.window.items if is_ranked(f)]
        now = {lv: 0 for lv in LEVELS}
        new = {lv: 0 for lv in LEVELS}
        changed = 0
        for f, r in self.window.items:
            if not is_ranked(f):
                continue
            n = assess(f, cfg)
            now[r.level] += 1
            new[n.level] += 1
            changed += n.level != r.level
        parts = " · ".join(f"{level(lv)}: {now[lv]} → {new[lv]}" for lv in reversed(LEVELS))
        self.preview.setText(tr("weights_preview", parts=parts, changed=changed, n=len(facs)))

    def _save(self) -> None:
        if not inputs_ok(self):
            return
        cfg = self.config()
        if not (cfg.thresholds[0] < cfg.thresholds[1] < cfg.thresholds[2]):
            QMessageBox.warning(self, self.windowTitle(), tr("err_thresholds"))
            return
        if not may_save(self.window.session, self):
            return
        db = self.window.db
        if self.lock.value() != lock_minutes(db):
            db.set_setting(SETTING_KEY, str(self.lock.value()))
            db.log("settings_change", "auto_lock", f"{self.lock.value()} min")
        calls = [(name.text().strip(), number.text().strip()) for name, number in self.calls]
        calls = [row for row in calls if any(row)]
        if calls != contacts(db):
            db.set_setting(CONTACTS_KEY, json.dumps(calls, ensure_ascii=False))
            db.log("settings_change", CONTACTS_KEY)
        old = asdict(self.window.cfg)
        stored = load_approval(db)
        appr = {"ref": self.appr_ref.text().strip(), "by": self.appr_by.text().strip(),
                "date": self.appr_date.date().toString("yyyy-MM-dd") if self.appr_ref.text().strip() else ""}
        from .plan_dialog import PLAN_KEY
        plan_cfg = self.plan_config()
        plan_changed = plan_cfg != self.plan_start
        if plan_changed:
            db.set_setting(PLAN_KEY, plan_cfg.to_json())
            db.log("settings_change", "inspection_plan", plan_cfg.to_json())
        if asdict(cfg) != old or plan_changed:
            if stored.get("ref") and appr == stored:
                # an approval covers the weights it was given for, not the new ones
                QMessageBox.information(self, self.windowTitle(), tr("w_approval_cleared", ref=stored["ref"]))
                appr = {"ref": "", "by": "", "date": ""}
        if asdict(cfg) != old:
            db.set_setting(CONFIG_KEY, json.dumps(asdict(cfg)))
            changes = [k for k in old if old[k] != asdict(cfg)[k]]
            db.log("settings_change", "risk_weights", ", ".join(changes))
            self.saved_config = cfg
        if appr != stored and (appr.get("ref") or stored.get("ref")):
            db.set_setting(APPROVAL_KEY, json.dumps(appr, ensure_ascii=False))
            db.log("settings_change", "method_approval", appr["ref"])
        self.accept()
