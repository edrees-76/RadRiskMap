"""Administrator settings: automatic lock and the risk-scoring weights (with approval record)."""
from __future__ import annotations

import json
from dataclasses import asdict

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (QDateEdit, QDialogButtonBox, QFormLayout, QGridLayout, QGroupBox,
                               QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QScrollArea, QSpinBox,
                               QTabWidget, QVBoxLayout, QWidget)

from ..core.model import is_ranked
from ..core.risk import LEVELS, RiskConfig, assess
from . import theme
from .i18n import enum, level, tr
from .widgets import ResizableDialog, SpinBox, set_date_format
from .idle_lock import DEFAULT_MINUTES, SETTING_KEY, lock_minutes

CONFIG_KEY = "risk_config"
APPROVAL_KEY = "method_approval"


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


class SettingsDialog(ResizableDialog):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.saved_config: RiskConfig | None = None
        self.setWindowTitle(tr("act_settings").replace("&", "").rstrip("."))
        self.resize(760, 680)
        lay = QVBoxLayout(self)
        tabs = QTabWidget()
        lay.addWidget(tabs, 1)

        # ------------------------------------------------------------ security
        sec = QWidget()
        f = QFormLayout(sec)
        self.lock = _spin(lock_minutes(window.db), 0, 240)
        self.lock.setSuffix(" " + tr("unit_minutes"))
        f.addRow(tr("f_auto_lock"), self.lock)
        hint = QLabel(tr("auto_lock_hint", n=DEFAULT_MINUTES))
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color:{theme.css('muted')};")
        f.addRow(hint)
        tabs.addTab(sec, tr("tab_security"))

        # ------------------------------------------------------------ weights
        cfg = window.cfg
        body = QWidget()
        wl = QVBoxLayout(body)
        intro = QLabel(tr("weights_intro"))
        intro.setWordWrap(True)
        wl.addWidget(intro)

        g = QGroupBox(tr("w_consequence"))
        gl = QGridLayout(g)
        self.cat = {}
        for i, k in enumerate(("1", "2", "3", "4", "5")):
            self.cat[k] = _spin(cfg.category_consequence[k], 1, 5)
            gl.addWidget(QLabel(tr("w_cat", n=k)), 0, i)
            gl.addWidget(self.cat[k], 1, i)
        self.setting = {}
        for i, k in enumerate(("urban", "suburban", "rural", "remote")):
            self.setting[k] = _spin(cfg.setting_modifier.get(k, 0))
            gl.addWidget(QLabel(f"{tr('f_setting').rstrip(':')}: {enum(k)}"), 2, i)
            gl.addWidget(self.setting[k], 3, i)
        self.dispersible = _spin(cfg.dispersible_modifier)
        gl.addWidget(QLabel(tr("w_dispersible")), 4, 0, 1, 2)
        gl.addWidget(self.dispersible, 4, 2)
        wl.addWidget(g)

        g = QGroupBox(tr("w_likelihood"))
        gl = QGridLayout(g)
        self.security = {}
        for i, k in enumerate(("adequate", "partial", "inadequate")):
            self.security[k] = _spin(cfg.security_base.get(k, 3), 1, 5)
            gl.addWidget(QLabel(f"{tr('f_security').rstrip(':')}: {enum(k)}"), 0, i)
            gl.addWidget(self.security[k], 1, i)
        self.threat = {}
        for i, k in enumerate(("low", "medium", "high")):
            self.threat[k] = _spin(cfg.threat_modifier.get(k, 0))
            gl.addWidget(QLabel(f"{tr('f_threat').rstrip(':')}: {enum(k)}"), 2, i)
            gl.addWidget(self.threat[k], 3, i)
        self.mobile = _spin(cfg.mobile_modifier)
        self.incident = _spin(cfg.incident_modifier)
        gl.addWidget(QLabel(tr("w_mobile")), 4, 0)
        gl.addWidget(self.mobile, 4, 1)
        gl.addWidget(QLabel(tr("w_incident")), 5, 0)
        gl.addWidget(self.incident, 5, 1)
        wl.addWidget(g)

        g = QGroupBox(tr("w_thresholds"))
        gl = QHBoxLayout(g)
        self.thr = []
        for name, v in zip(LEVELS[1:], cfg.thresholds):
            sb = _spin(v, 2, 10)
            self.thr.append(sb)
            gl.addWidget(QLabel(f"{level(name)} ≥"))
            gl.addWidget(sb)
        gl.addStretch()
        wl.addWidget(g)

        appr = load_approval(window.db)
        g = QGroupBox(tr("w_approval"))
        fl = QFormLayout(g)
        self.appr_ref = QLineEdit(appr.get("ref", ""))
        self.appr_by = QLineEdit(appr.get("by", ""))
        self.appr_date = QDateEdit()
        self.appr_date.setCalendarPopup(True)
        set_date_format(self.appr_date)
        d = QDate.fromString(appr.get("date", ""), "yyyy-MM-dd")
        self.appr_date.setDate(d if d.isValid() else QDate.currentDate())
        fl.addRow(tr("f_appr_ref"), self.appr_ref)
        fl.addRow(tr("f_appr_by"), self.appr_by)
        fl.addRow(tr("f_appr_date"), self.appr_date)
        wl.addWidget(g)

        self.preview = QLabel()
        self.preview.setWordWrap(True)
        self.preview.setStyleSheet(f"background:{theme.css('note_bg')};border:1px solid {theme.css('note_border')};"
                                   "padding:6px;")
        wl.addWidget(self.preview)
        row = QHBoxLayout()
        reset = QPushButton(tr("btn_defaults"))
        reset.clicked.connect(self._defaults)
        row.addWidget(reset)
        row.addStretch()
        wl.addLayout(row)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(body)
        tabs.addTab(scroll, tr("tab_weights"))

        # ------------------------------------------------------------ inspection plan
        from .plan_dialog import load_plan_config
        pc = load_plan_config(window.db)
        self.plan_start = pc
        page = QWidget()
        pl = QVBoxLayout(page)
        g = QGroupBox(tr("plan_months_title"))
        gl = QGridLayout(g)
        self.plan_months = {}
        for i, lv in enumerate(reversed(LEVELS)):
            self.plan_months[lv] = _spin(pc.months[lv], 1, 60)
            gl.addWidget(QLabel(level(lv)), i, 0)
            gl.addWidget(self.plan_months[lv], i, 1)
        self.plan_unranked = _spin(pc.unranked_months, 1, 60)
        gl.addWidget(QLabel(tr("plan_unranked")), len(LEVELS), 0)
        gl.addWidget(self.plan_unranked, len(LEVELS), 1)
        pl.addWidget(g)
        g = QGroupBox(tr("plan_caps_title"))
        gl = QGridLayout(g)
        self.plan_caps = {}
        for i, k in enumerate(pc.max_months):
            self.plan_caps[k] = _spin(pc.max_months[k], 1, 60)
            gl.addWidget(QLabel(tr(f"plan_cap_{k}")), i, 0)
            gl.addWidget(self.plan_caps[k], i, 1)
        pl.addWidget(g)
        hint = QLabel(tr("plan_hint"))
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color:{theme.css('muted')};")
        pl.addWidget(hint)
        pl.addStretch()
        tabs.addTab(page, tr("tab_plan"))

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
        for sb, v in zip(self.thr, d.thresholds):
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
        cfg = self.config()
        if not (cfg.thresholds[0] < cfg.thresholds[1] < cfg.thresholds[2]):
            QMessageBox.warning(self, self.windowTitle(), tr("err_thresholds"))
            return
        db = self.window.db
        if self.lock.value() != lock_minutes(db):
            db.set_setting(SETTING_KEY, str(self.lock.value()))
            db.log("settings_change", "auto_lock", f"{self.lock.value()} min")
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
