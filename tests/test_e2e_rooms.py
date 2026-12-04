"""Dos personas usan una sala en vivo desde dos navegadores: crear con un toque, entrar con el código de
4 números, chat, «Quiero hablar» (aviso a todo el grupo), ceder la palabra, «Decirlo en voz alta» y los turnos."""
import os
import re

import pytest

pw = pytest.importorskip("playwright.sync_api")
from alertasilente.app import Services  # noqa: E402
from alertasilente.webserver import AlertaWebServer  # noqa: E402

PW = "Sala-Prueba_89"


def enter_code(page, code):
    for d in code:
        page.locator(f'[data-keypad] .key[data-key="{d}"]').first.click()


def go(page, view):
    page.locator(f'[data-action="nav"][data-view="{view}"]:visible').first.click()
    page.wait_for_selector(f'body[data-view="{view}"]')


def test_two_people_live_room_hand_and_dual_reply(tmp_path):
    sv = Services(db_path=tmp_path / "social.db", simulate=True, console=False, custom_path=None)
    sv.accounts.register("ana", PW)
    sv.accounts.register("luis", PW)
    server = AlertaWebServer(sv, port=0, https=False)
    url = server.start()
    try:
        with pw.sync_playwright() as p:
            try:
                b = p.chromium.launch(executable_path=os.environ.get("ALERTASILENTE_TEST_BROWSER"))
            except Exception as exc:
                pytest.skip(str(exc))
            pages, errors = [], []
            for name in ("ana", "luis"):
                page = b.new_context(viewport={"width": 390, "height": 844}).new_page()
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto(url); page.fill("#a-user", name); page.fill("#a-pass", PW); page.click("button[type=submit]")
                page.wait_for_selector(".listen")
                go(page, "rooms")
                pages.append(page)
            ana, luis = pages
            # Ana crea una sala rápida: recibe un código de 4 números (sin escribir direcciones IP)
            ana.click('[data-do="quick-create"]')
            ana.wait_for_selector(".big-code")
            code = ana.inner_text(".big-code").strip()
            assert re.fullmatch(r"\d{4}", code)
            ana.locator('#room-dlg button[value="close"]').click()
            # Luis entra con el teclado grande
            luis.click('[data-do="show-keypad"]')
            enter_code(luis, code)
            luis.wait_for_selector("#messages")
            ana.wait_for_selector('#members .member[data-user="luis"].online', timeout=10000)   # presencia en vivo
            luis.fill("#body", "¿Vamos a las seis?"); luis.click('[data-do="send"]')
            ana.wait_for_selector('#messages:has-text("¿Vamos a las seis?")')
            # «Quiero hablar»: a Ana le aparece el aviso ámbar con «Ceder la palabra»
            luis.click('#hand-btn')
            ana.wait_for_selector('.banner.amber:has-text("luis quiere hablar")', timeout=10000)
            assert ana.locator('#members .member[data-user="luis"] .hand-badge').count() == 1
            ana.click('[data-do="give"][data-user="luis"]')
            luis.wait_for_selector('.banner.blue:has-text("Tienes la palabra")', timeout=10000)
            # respuesta doble: al chat y en voz alta
            ana.locator('#messages .bubble').first.click()
            ana.fill("#body", "Sí, a las seis."); ana.click('[data-do="say"]')
            luis.wait_for_selector('#messages:has-text("Sí, a las seis.")')
            assert "leído en voz alta" in luis.inner_text("#messages")
            # en la lista de salas se ve cuántas personas están en línea
            luis.click('[data-do="back"]')
            luis.wait_for_selector(".room-card")
            assert "en línea" in luis.inner_text(".room-card")
            # Turnos: Ana abre un punto de atención; Luis pide número con el código y recibe el llamado
            go(ana, "places"); go(luis, "places")
            ana.click('[data-cmd="open"]'); ana.click('[data-cmd="newDesk"]')
            ana.wait_for_selector(".desk-card .code-pill")
            desk = re.search(r"\d{4}", ana.inner_text(".desk-card .code-pill")).group(0)
            luis.click('[data-cmd="join"]')
            luis.locator('[name="desk-code"]').fill(desk)
            luis.locator('[name="desk-code"]').press('Enter')
            luis.click('[data-cmd="auto-ticket"]')
            luis.wait_for_selector(".ticket-card.blue")
            ana.wait_for_selector('.desk-card [data-cmd="callNext"]:not([disabled])', timeout=10000)
            ana.click('.desk-card [data-cmd="callNext"]')
            luis.wait_for_selector(".ticket-card.amber", timeout=10000)
            assert "Ventanilla 1" in luis.inner_text(".ticket-card")
            luis.click('.ticket-card [data-cmd="repeat"]')
            luis.wait_for_selector('.ticket-card:has-text("Pediste que repitan")')
            ana.get_by_role('button', name='Repetir llamado del turno A-01').click()
            luis.wait_for_selector('.ticket-card:has-text("¡Te llaman!")')
            luis.click('.ticket-card [data-cmd="here"]')
            luis.wait_for_selector(".ticket-card.ok", timeout=10000)
            # alertas en Inicio: la crítica se muestra primero aunque llegue otra
            go(ana, "home")
            ana.click('[data-action=sim][data-key=fire_alarm]')
            ana.evaluate("document.querySelector('[data-action=sim][data-key=dog_bark]').click()")
            assert "incendio" in ana.locator("#overlay h2").inner_text().lower()
            ana.click('[data-action=dismiss]'); assert "Ladrido" in ana.locator("#overlay h2").inner_text()
            assert not errors, errors
            b.close()
    finally:
        server.stop(); sv.close()


def test_board_reader_ocr(tmp_path):
    """El lector de pantallas de turnos reconoce un número dibujado (OCR en el navegador)."""
    sv = Services(db_path=tmp_path / "o.db", simulate=True, console=False, custom_path=None)
    sv.accounts.register("ana", PW)
    server = AlertaWebServer(sv, port=0, https=False)
    url = server.start()
    try:
        with pw.sync_playwright() as p:
            try:
                b = p.chromium.launch(executable_path=os.environ.get("ALERTASILENTE_TEST_BROWSER"))
            except Exception as exc:
                pytest.skip(str(exc))
            page = b.new_page()
            page.goto(url); page.fill("#a-user", "ana"); page.fill("#a-pass", PW); page.click("button[type=submit]")
            page.wait_for_selector(".listen")
            ocr = page.evaluate("""async () => {
                const {createBoardReader}=await import('./js/media-tools.js');
                const reader=await createBoardReader();
                const canvas=document.createElement('canvas');canvas.width=480;canvas.height=120;
                const c=canvas.getContext('2d');c.fillStyle='white';c.fillRect(0,0,480,120);
                c.fillStyle='black';c.font='72px Arial';c.fillText('B-24',40,85);
                try{return await reader.read(canvas);}finally{await reader.close();}
            }""")
            assert "B-24" in " ".join(ocr)
            b.close()
    finally:
        server.stop(); sv.close()
