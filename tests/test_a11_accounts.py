"""A11 · cuentas locales: hash seguro, validación, bloqueo por intentos y sesiones."""
import pytest

from alertasilente.accounts import (AccountError, AccountLocked, AccountStore, AuthError, SessionManager,
                                    hash_password, password_strength, validate_password, validate_username,
                                    verify_hash)
from alertasilente.database import Database


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


@pytest.fixture
def store():
    clock = Clock()
    s = AccountStore(Database(":memory:"), clock=clock)
    s.clock = clock
    return s


def test_hash_is_salted_and_verifies():
    a, b = hash_password("Clave-Segura-9"), hash_password("Clave-Segura-9")
    assert a != b and a.startswith("scrypt$")
    assert "Clave-Segura-9" not in a
    assert verify_hash("Clave-Segura-9", a) and not verify_hash("otra", a)
    assert not verify_hash("x", "basura") and not verify_hash("x", "md5$1$2$3$4$5")


def test_unicode_passwords_are_normalized():
    composed = "contraseña-Ñandú1"
    decomposed = "contrasen\u0303a-N\u0303andu\u0301" "1"        # mismas letras con tildes separadas
    assert composed != decomposed
    assert verify_hash(decomposed, hash_password(composed))


@pytest.mark.parametrize("name,ok", [("dylan", True), ("ma.ria_2", True), ("ab", False), ("Con Espacio", False),
                                     ("_inicio", False), ("a" * 33, False), ("", False)])
def test_username_rules(name, ok):
    assert (validate_username(name) == []) is ok


@pytest.mark.parametrize("pw,ok", [("Hola_2026!", True), ("corto1", False), ("12345678", False),
                                   ("aaaaaaaaaa", False), ("solo letras ok", True),
                                   ("una frase larga de contrasena", True), ("x" * 200, False)])
def test_password_rules(pw, ok):
    assert (validate_password(pw, "dylan") == []) is ok


def test_password_equal_to_username_rejected():
    assert validate_password("dylan1234", "dylan1234")


def test_create_and_verify(store):
    store.create("Dylan", "Hola_2026!")
    assert store.has_accounts() and [a.username for a in store.list_users()] == ["dylan"]
    assert store.verify("DYLAN", "Hola_2026!").username == "dylan"
    with pytest.raises(AuthError):
        store.verify("dylan", "mala")


def test_duplicate_and_weak_rejected(store):
    store.create("ana", "Hola_2026!")
    with pytest.raises(AccountError, match="ya existe"):
        store.create("ANA", "Otra_clave_9")
    with pytest.raises(AccountError):
        store.create("beto", "123")


def test_unknown_user_message_is_the_same(store):
    store.create("ana", "Hola_2026!")
    msgs = set()
    for user in ("ana", "nadie"):
        with pytest.raises(AuthError) as err:
            store.verify(user, "incorrecta")
        msgs.add(str(err.value))
    assert len(msgs) == 1                      # no se revela si el usuario existe


def test_lockout_grows_and_expires(store):
    store.create("ana", "Hola_2026!")
    for _ in range(4):
        with pytest.raises(AuthError):
            store.verify("ana", "mala")
    with pytest.raises(AccountLocked) as lock:
        store.verify("ana", "mala")                     # 5.º fallo: bloqueo de 30 s
    assert 29 <= lock.value.wait_s <= 30
    with pytest.raises(AccountLocked):
        store.verify("ana", "Hola_2026!")               # bloqueada: ni la clave correcta entra
    store.clock.t += 31
    assert store.verify("ana", "Hola_2026!").username == "ana"
    for _ in range(5):                                  # el contador se reinició al entrar bien
        with pytest.raises((AuthError, AccountLocked)):
            store.verify("ana", "mala")
    store.clock.t += 31
    with pytest.raises(AccountLocked) as lock2:
        store.verify("ana", "mala")
    assert lock2.value.wait_s > 30                      # sigue creciendo si insiste (60 s)


def test_change_password_and_delete(store):
    store.create("ana", "Hola_2026!")
    with pytest.raises(AuthError):
        store.change_password("ana", "mala", "Nueva_clave_77")
    store.change_password("ana", "Hola_2026!", "Nueva_clave_77")
    assert store.verify("ana", "Nueva_clave_77")
    with pytest.raises(AuthError):
        store.verify("ana", "Hola_2026!")
    store.delete("ana")
    assert not store.has_accounts()


def test_plain_password_never_stored(store):
    store.create("ana", "Hola_2026!")
    dump = " ".join(v for _, v in store.db.list_prefs(""))
    assert "Hola_2026!" not in dump


def test_wipe_removes_accounts(store):
    store.create("ana", "Hola_2026!")
    store.create("beto", "Otra_clave_9")
    assert store.wipe() == 2 and not store.has_accounts()


def test_sessions_expire():
    clock = Clock()
    sm = SessionManager(ttl_s=10, clock=clock)
    tok = sm.open("ana")
    assert sm.user_for(tok) == "ana" and sm.user_for("falso") is None and sm.user_for(None) is None
    clock.t += 11
    assert sm.user_for(tok) is None
    tok2 = sm.open("ana")
    sm.close(tok2)
    assert sm.user_for(tok2) is None


def test_strength_meter():
    assert password_strength("")[0] == 0
    assert password_strength("abc")[1] == "Débil"
    assert password_strength("Hola_2026!Segura")[0] == 3
