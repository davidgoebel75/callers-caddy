"""Programmversion fuer alle Module ausser main (intern#321).

Quelle bleibt `__version__` in main.py (build.py und check_release.py lesen sie
dort als Text); main meldet sie beim Start hier an. Niemals `import main`: das
laufende Programm heisst `__main__`, der Import fuehrte main.py ein zweites Mal
aus, und der Doppelstart-Schutz beendete den Thread per sys.exit().
"""
QT_FREE = True

_version = "?"


def set_app_version(version: str) -> None:
    global _version
    _version = version


def app_version() -> str:
    return _version
