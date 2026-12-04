"""Registro técnico: archivo rotativo, sin audio ni transcripciones."""
import logging

from alertasilente.logging_setup import reset_logging_for_tests, setup_logging


def test_setup_is_idempotent_and_writes_file(tmp_path):
    reset_logging_for_tests()
    try:
        log = setup_logging(tmp_path / "x" / "a.log", console=True)
        assert setup_logging(tmp_path / "otro.log") is log
        handlers = len(log.handlers)
        logging.getLogger("alertasilente.test").info("evento técnico")
        for h in log.handlers:
            h.flush()
        assert "evento técnico" in (tmp_path / "x" / "a.log").read_text(encoding="utf-8")
        assert len(log.handlers) == handlers == 2
    finally:
        reset_logging_for_tests()


def test_unwritable_folder_falls_back(tmp_path):
    reset_logging_for_tests()
    try:
        blocker = tmp_path / "archivo"
        blocker.write_text("x")
        log = setup_logging(blocker / "sub" / "a.log")       # no se puede crear la carpeta
        logging.getLogger("alertasilente.test").warning("no falla")
        assert log.handlers
    finally:
        reset_logging_for_tests()
