import os
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

pytest.importorskip("playwright")
from playwright.sync_api import sync_playwright, expect  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
HEADED = os.environ.get("HEADED") == "1"
SLOW_MO = int(os.environ.get("SLOW_MO", "400" if HEADED else "0"))


# ---------------- فیکسچرها ----------------

def _free_port():
    with socket.socket() as s:
        s.bind(("localhost", 0))
        return s.getsockname()[1]


@pytest.fixture
def app_url(tmp_path):
    """برنامه را در یک پوشه‌ی موقت اجرا می‌کند تا داده‌ی واقعی دست نخورد."""
    if (ROOT / "fonts").exists():
        shutil.copytree(ROOT / "fonts", tmp_path / "fonts")  # برای PDF

    port = _free_port()
    proc = subprocess.Popen(
        [
            sys.executable, "-m", "streamlit", "run", str(ROOT / "app.py"),
            "--server.headless", "true",
            "--server.port", str(port),
            "--browser.gatherUsageStats", "false",
        ],
        cwd=tmp_path,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    url = f"http://localhost:{port}"
    for _ in range(60):
        try:
            urllib.request.urlopen(f"{url}/_stcore/health", timeout=1)
            break
        except Exception:
            time.sleep(0.5)
    else:
        proc.kill()
        pytest.fail("برنامه‌ی Streamlit بالا نیامد")

    yield url
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()


@pytest.fixture(scope="session")
def browser():
    with sync_playwright() as p:
        b = p.chromium.launch(headless=not HEADED, slow_mo=SLOW_MO)
        yield b
        b.close()


@pytest.fixture
def page(browser, app_url):
    ctx = browser.new_context(viewport={"width": 1400, "height": 900}, accept_downloads=True)
    pg = ctx.new_page()
    pg.set_default_timeout(15000)
    pg.goto(app_url)
    pg.wait_for_selector('[data-testid="stSidebar"]')
    yield pg
    ctx.close()


# ---------------- توابع کمکی ----------------

def sidebar(page):
    return page.locator('[data-testid="stSidebar"]')


def add_expense(page, date, category, amount, description=""):
    sb = sidebar(page)
    sb.get_by_label("تاریخ", exact=True).fill(date)
    sb.get_by_label("تاریخ", exact=True).press("Tab")
    sb.get_by_label("دسته‌بندی", exact=True).click()
    page.get_by_role("option", name=category, exact=True).click()
    sb.get_by_label("مبلغ (تومان)").fill(str(amount))
    sb.get_by_label("مبلغ (تومان)").press("Tab")
    if description:
        sb.get_by_label("توضیحات (اختیاری)").fill(description)
        sb.get_by_label("توضیحات (اختیاری)").press("Tab")
    sb.get_by_role("button", name="ثبت هزینه", exact=True).click()


def set_budget(page, category, amount):
    sb = sidebar(page)
    sb.get_by_label("دسته", exact=True).click()
    page.get_by_role("option", name=category, exact=True).click()
    sb.get_by_label("سقف بودجه (تومان)").fill(str(amount))
    sb.get_by_label("سقف بودجه (تومان)").press("Tab")
    sb.get_by_role("button", name="ذخیره‌ی بودجه").click()
    expect(sb.get_by_text("بودجه ذخیره شد")).to_be_visible()


def open_tab(page, name):
    page.get_by_role("tab", name=re.compile(name)).click()


def metric(page, label):
    return page.get_by_test_id("stMetric").filter(has_text=label)


# ---------------- سناریوها ----------------

def test_1_empty_state(page):
    expect(page.get_by_text("هنوز هزینه‌ای ثبت نشده")).to_be_visible()


def test_2_add_valid_expense(page):
    add_expense(page, "1405-09-05", "خوراک", 100000, "ناهار")
    expect(sidebar(page).get_by_text("هزینه ثبت شد")).to_be_visible()
    expect(metric(page, "جمع هزینه‌های ماه")).to_contain_text("100,000")
    expect(metric(page, "تعداد تراکنش")).to_contain_text("1")
    expect(page.get_by_text("هنوز هزینه‌ای ثبت نشده")).to_have_count(0)


def test_3_zero_amount_shows_error(page):
    add_expense(page, "1405-09-05", "خوراک", 0)
    expect(sidebar(page).get_by_text("مبلغ باید بیشتر از صفر باشد")).to_be_visible()
    expect(page.get_by_text("هنوز هزینه‌ای ثبت نشده")).to_be_visible()


def test_4_invalid_date_shows_error(page):
    add_expense(page, "1405-13-01", "خوراک", 1000)
    expect(sidebar(page).get_by_text("تاریخ نامعتبر است")).to_be_visible()
    expect(page.get_by_text("هنوز هزینه‌ای ثبت نشده")).to_be_visible()


def test_5_budget_exceeded_warning(page):
    add_expense(page, "1405-09-05", "خوراک", 100000)
    expect(sidebar(page).get_by_text("هزینه ثبت شد")).to_be_visible()

    set_budget(page, "خوراک", 1000)
    open_tab(page, "بودجه")
    expect(page.get_by_text("از سقف عبور کرده است")).to_be_visible()

    set_budget(page, "خوراک", 5000000)
    open_tab(page, "بودجه")
    expect(page.get_by_text("از سقف عبور کرده است")).to_have_count(0)


def test_6_two_months_totals_and_change(page):
    add_expense(page, "1405-08-05", "خوراک", 100000)
    expect(sidebar(page).get_by_text("هزینه ثبت شد")).to_be_visible()
    add_expense(page, "1405-09-05", "قبوض", 150000)
    expect(metric(page, "تعداد تراکنش")).to_contain_text("1")
    add_expense(page, "1405-09-06", "تفریح", 50000)
    expect(metric(page, "تعداد تراکنش")).to_contain_text("2")

    # ماه پیش‌فرض جدیدترین ماه (۰۹) است: جمع ۲۰۰,۰۰۰ و رشد ۱۰۰٪ نسبت به ماه ۰۸
    expect(metric(page, "جمع هزینه‌های ماه")).to_contain_text("200,000")
    expect(metric(page, "تغییر نسبت به ماه قبل")).to_contain_text("100.0%")


def test_7_export_buttons_and_download(page):
    add_expense(page, "1405-09-05", "خوراک", 100000, "ناهار")
    expect(sidebar(page).get_by_text("هزینه ثبت شد")).to_be_visible()
    open_tab(page, "خروجی")

    buttons = page.get_by_test_id("stDownloadButton")
    expect(buttons).to_have_count(3)
    expect(page.get_by_text("دانلود CSV")).to_be_visible()
    expect(page.get_by_text("دانلود Excel")).to_be_visible()
    expect(page.get_by_text("دانلود PDF")).to_be_visible()

    with page.expect_download() as info:
        page.get_by_text("دانلود CSV").click()
    assert info.value.suggested_filename == "expenses_1405-09.csv"