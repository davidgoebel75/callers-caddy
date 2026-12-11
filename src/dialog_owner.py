"""owned_dialog: Dialog nach dem with-Block abraeumen (intern#304).

Eigenes Blatt-Modul ohne weitere Abhaengigkeiten, damit die Hilfsprogramme
(class_designer, migration) es nutzen koennen, ohne ueber ui_helpers die
halbe App samt numpy/scipy in ihre EXE zu ziehen. ui_helpers reicht es
weiter, bestehende Importe von dort bleiben gueltig.
"""
import contextlib


@contextlib.contextmanager
def owned_dialog(dlg):
    """Dialog fuer einen with-Block: danach per deleteLater() abgeraeumt.

    Ein Dialog mit Parent bleibt nach exec() sonst am Parent haengen, samt
    Kindern, Timern und Python-Verweisen; davon stuerzte die App ab
    (intern#303). Werte im with-Block lesen, danach ist der Dialog weg,
    auch nach einer Ausnahme (intern#304).
    """
    try:
        yield dlg
    finally:
        dlg.deleteLater()
