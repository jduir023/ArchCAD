"""Store license gate for printing and export.

An unpackaged app (the MSI, or a source launch) gets a dummy Windows license:
active, not a trial, and an empty sku_store_id. Treating that as a purchase
would unlock every copy. A real purchase needs a non-empty Store SKU that is
active and not a trial. Anything else, including a failed read, stays locked.
"""

PROMPT = "Printing and export unlock when you buy DennCad ($29.99, one time)."
REVIEW_TEXT = "If DennCad has been useful, a short review on the Microsoft Store helps."
REVIEW_UNAVAILABLE = "The Store review page is not on this install yet."
REVIEW_ASK_AT = 3
REVIEW_SNOOZE = 5
REVIEW_MAX = 3

_override = None  # True purchased, False trial, None ask Windows
_cached = False
_suppress = False
_ctx = None
_handler = None
_watching = False


def license_is_paid(lic) -> bool:
    sku = str(getattr(lic, "sku_store_id", "") or "").strip()
    if not sku:
        return False
    if not bool(getattr(lic, "is_active", False)):
        return False
    if bool(getattr(lic, "is_trial", False)):
        return False
    return True


def force(state) -> None:
    """Test hook. True unlocks, False locks, None reads the Store again."""
    global _override, _cached
    if state is True:
        _override = True
        _cached = True
    elif state is False:
        _override = False
        _cached = False
    else:
        _override = None
        refresh()


def suppress_prompt(on: bool = True) -> None:
    """Skip the Buy dialog. Offscreen tests use this so exec() cannot block."""
    global _suppress
    _suppress = bool(on)


def is_unlocked() -> bool:
    if _override is True:
        return True
    if _override is False:
        return False
    return _cached


def _context():
    global _ctx
    if _ctx is None:
        from winrt.windows.services.store import StoreContext
        _ctx = StoreContext.get_default()
    return _ctx


def _read_license():
    return _context().get_app_license_async().get()


def refresh() -> bool:
    global _cached
    if _override is not None:
        _cached = bool(_override)
        return _cached
    try:
        _cached = license_is_paid(_read_license())
    except Exception:
        _cached = False
    return _cached


def watch() -> None:
    """Recheck when Windows says an offline license changed."""
    global _handler, _watching
    if _watching:
        return
    try:
        ctx = _context()

        def _changed(*_args):
            if _override is None:
                refresh()

        ctx.add_offline_licenses_changed(_changed)
        _handler = _changed
        _watching = True
    except Exception:
        return


def _store_id(ctx) -> str:
    try:
        found = ctx.get_store_product_for_current_app_async().get()
    except Exception:
        found = None
    product = getattr(found, "product", None)
    if product is not None:
        for name in ("store_id", "sku_store_id"):
            value = str(getattr(product, name, "") or "").strip()
            if value:
                return value
        skus = getattr(product, "skus", None)
        if skus:
            try:
                value = str(getattr(skus[0], "store_id", "") or "").strip()
                if value:
                    return value
            except Exception:
                pass
    try:
        value = str(getattr(_read_license(), "sku_store_id", "") or "").strip()
    except Exception:
        value = ""
    return value


def _purchase(parent) -> bool:
    if _override is not None:
        return is_unlocked()
    try:
        ctx = _context()
        store_id = _store_id(ctx)
        if not store_id:
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.information(
                parent,
                "DennCad",
                "This install has no Store product yet, so the purchase cannot finish.",
            )
            return False
        ctx.request_purchase_async(store_id).get()
    except Exception:
        return False
    return bool(refresh()) and is_unlocked()


def _store_formatted_price() -> str:
    """Store price string such as $29.99. Empty when this install has no product."""
    try:
        found = _context().get_store_product_for_current_app_async().get()
    except Exception:
        return ""
    product = getattr(found, "product", None)
    if product is None:
        return ""
    price = getattr(product, "price", None)
    return str(getattr(price, "formatted_price", "") or "").strip()


def unlock_prompt() -> str:
    price = _store_formatted_price() or "$29.99"
    return f"Printing and export unlock when you buy DennCad ({price}, one time)."


def _prompt(parent) -> bool:
    from PySide6.QtWidgets import QMessageBox
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Information)
    box.setWindowTitle("DennCad")
    box.setText(unlock_prompt())
    buy = box.addButton("Buy", QMessageBox.ButtonRole.AcceptRole)
    box.addButton("Not now", QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(buy)
    box.exec()
    if box.clickedButton() is not buy:
        return False
    return _purchase(parent)


def _flag(value) -> bool:
    return value in (True, "true", "True", "1", 1)


def _count(value) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def review_due(launches, prompts, snooze_until, done) -> bool:
    """Ask once the app has been opened a few times, then back off."""
    if done:
        return False
    if _count(prompts) >= REVIEW_MAX:
        return False
    if _count(launches) < _count(snooze_until):
        return False
    return _count(launches) >= REVIEW_ASK_AT


def _review_settings():
    import os
    from PySide6.QtCore import QSettings
    # The org/app form is always NativeFormat (HKCU). With the optional
    # DENNCAD_SETTINGS_INI profile (main.apply_settings_ini_override) keep it
    # in that INI folder too, so an isolated run never writes HKCU.
    if (os.environ.get("DENNCAD_SETTINGS_INI") or "").strip() \
            and QSettings.defaultFormat() == QSettings.Format.IniFormat:
        return QSettings(QSettings.Format.IniFormat, QSettings.Scope.UserScope,
                         "DennTech", "DennCad")
    return QSettings("DennTech", "DennCad")


def current_install_id() -> str:
    """Store package family, or unpackaged for the source tree and the MSI.

    The review flags live in the shared DennCad settings. The id keeps a
    Store install from inheriting "stop asking" from this PC's other copy.
    """
    try:
        import ctypes
        get_name = ctypes.windll.kernel32.GetCurrentPackageFamilyName
        get_name.argtypes = [ctypes.POINTER(ctypes.c_uint), ctypes.c_wchar_p]
        get_name.restype = ctypes.c_long
        length = ctypes.c_uint(0)
        rc = get_name(ctypes.byref(length), None)
        if rc == 15700 or length.value < 2:
            return "unpackaged"
        buf = ctypes.create_unicode_buffer(length.value)
        held = ctypes.c_uint(length.value)
        rc = get_name(ctypes.byref(held), buf)
        family = buf.value.strip() if rc == 0 else ""
        if family:
            safe = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in family)
            return "store-" + safe
    except Exception:
        pass
    return "unpackaged"


def _review_item(install_id: str, name: str) -> str:
    return f"review/{install_id}/{name}"


def _drop_setting(settings, key) -> None:
    remove = getattr(settings, "remove", None)
    if callable(remove):
        remove(key)
        return
    data = getattr(settings, "data", None)
    if isinstance(data, dict):
        data.pop(key, None)


def _migrate_legacy_review(settings, install_id: str) -> None:
    """Move the old shared keys into the unpackaged bucket only."""
    if install_id != "unpackaged":
        return
    if settings.value(_review_item(install_id, "review_launches")) is not None:
        return
    legacy = (
        "review_launches",
        "review_prompts",
        "review_snooze_until",
        "review_done",
    )
    if all(settings.value(old) is None for old in legacy):
        return
    for old in legacy:
        value = settings.value(old)
        if value is not None:
            settings.setValue(_review_item(install_id, old), value)
            _drop_setting(settings, old)


def _review_dialog(parent) -> str:
    from PySide6.QtWidgets import QMessageBox
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Information)
    box.setWindowTitle("DennCad")
    box.setText(REVIEW_TEXT)
    leave = box.addButton("Leave a review", QMessageBox.ButtonRole.AcceptRole)
    box.addButton("Not now", QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(leave)
    box.exec()
    if box.clickedButton() is leave:
        return "review"
    return "later"


def request_review() -> bool:
    """Open the Store rate-and-review dialog. False when this install has none."""
    try:
        result = _context().request_rate_and_review_app_async().get()
    except Exception:
        return False
    if result is None:
        return False
    status = getattr(result, "status", None)
    name = getattr(status, "name", None) or str(status or "")
    return "error" not in str(name).lower()


def _review_unavailable(parent, _text) -> None:
    from PySide6.QtWidgets import QMessageBox
    QMessageBox.information(parent, "DennCad", REVIEW_UNAVAILABLE)


def maybe_ask_review(parent=None, settings=None, showed_disclaimer=False,
                     ask_fn=None, review_fn=None, note_fn=None,
                     install_id=None) -> bool:
    """Count this open. Show the review ask only when it is due.

    The first-launch disclaimer owns that open. Tests pass ask_fn so the
    real dialog never runs. install_id separates a Store package from the
    MSI and the source tree, which share one settings hive.
    """
    settings = settings if settings is not None else _review_settings()
    install_id = install_id or current_install_id()
    _migrate_legacy_review(settings, install_id)
    launches_key = _review_item(install_id, "review_launches")
    prompts_key = _review_item(install_id, "review_prompts")
    snooze_key = _review_item(install_id, "review_snooze_until")
    done_key = _review_item(install_id, "review_done")
    launches = _count(settings.value(launches_key, 0)) + 1
    settings.setValue(launches_key, launches)
    if showed_disclaimer:
        return False
    done = _flag(settings.value(done_key))
    prompts = _count(settings.value(prompts_key, 0))
    snooze = _count(settings.value(snooze_key, 0))
    if not review_due(launches, prompts, snooze, done):
        return False
    settings.setValue(prompts_key, prompts + 1)
    choice = (ask_fn or _review_dialog)(parent)
    if choice == "review":
        settings.setValue(done_key, True)
        opened = (review_fn or request_review)()
        if not opened:
            (note_fn or _review_unavailable)(parent, REVIEW_UNAVAILABLE)
        return True
    settings.setValue(snooze_key, launches + REVIEW_SNOOZE)
    return False


def allow(parent=None) -> bool:
    """True when printing or export may continue."""
    if _override is None:
        refresh()
    if is_unlocked():
        return True
    if _suppress:
        return False
    if _prompt(parent):
        return True
    return is_unlocked()
