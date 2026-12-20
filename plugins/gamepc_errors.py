"""Readable HTTP answers for errors from the game PC (SMB share) and from download servers.

Without this, a locked file, a name collision or a stuck SMB connection reached the browser as a bare HTTP 500 with a
Python exception text, and landed in the crash log as a server bug. These are conditions the user can act on, so they
get a 409/503/502 with a Dutch message (the UI translates it to English via i18n-en.js) and an English `detail_en`.
"""
from __future__ import annotations

from fastapi import Request
from fastapi.responses import JSONResponse

STATUS_SHARING_VIOLATION = 0xC0000043
STATUS_OBJECT_NAME_COLLISION = 0xC0000035
STATUS_ACCESS_DENIED = 0xC0000022

IN_USE = ("Bestand is in gebruik op de game-pc ({}). Sluit eerst de game af en probeer opnieuw",
          "File is in use on the game PC ({}). Close the game first and try again")
EXISTS = ("Er staat al een bestand met deze naam op de game-pc ({}). Vernieuw de pagina en probeer opnieuw",
          "A file with this name already exists on the game PC ({}). Refresh the page and try again")
DENIED = ("Geen schrijfrechten op de game-pc ({}). Controleer de rechten van de gedeelde map",
          "No write permission on the game PC ({}). Check the permissions of the shared folder")
STALE = ("Verbinding met de game-pc was verbroken en is vernieuwd. Probeer opnieuw",
         "The connection to the game PC was lost and has been renewed. Try again")
DOWNLOAD = ("Downloadserver niet bereikbaar. Controleer de internetverbinding van ModLab en probeer later opnieuw",
            "Download server unreachable. Check ModLab's internet connection and try again later")


def _name(e, second=False):
    """Alleen de bestandsnaam: het volledige UNC-pad bevat het adres van de game-pc. Bij een hernoeming is filename2
    het doel, en dat is het bestand dat al bestaat."""
    raw = str((second and getattr(e, "filename2", None)) or getattr(e, "filename", "") or "")
    return raw.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1] or "?"


def _answer(status, pair, *args):
    nl, en = pair
    return JSONResponse({"detail": nl.format(*args), "detail_en": en.format(*args)}, status_code=status)


def smb_os_error(e):
    """SMBOSError -> antwoord, of None als het geen bekende situatie is."""
    st = getattr(e, "ntstatus", None)
    if st == STATUS_SHARING_VIOLATION:
        return _answer(409, IN_USE, _name(e))
    if st == STATUS_OBJECT_NAME_COLLISION:
        return _answer(409, EXISTS, _name(e, second=True))
    if st == STATUS_ACCESS_DENIED:
        return _answer(403, DENIED, _name(e))
    return None


def register(app):
    try:
        from smbprotocol.exceptions import SMBException, SMBOSError
    except ImportError:  # smbprotocol ontbreekt: dan komen deze fouten ook niet voor
        SMBException = SMBOSError = None

    if SMBOSError is not None:
        @app.exception_handler(SMBOSError)
        async def smb_oserror(request: Request, exc):
            r = smb_os_error(exc)
            if r is None:
                raise exc
            return r

        @app.exception_handler(SMBException)
        async def smb_exception(request: Request, exc):
            from plugins.fh6_cars import reset_smb_sessions, stale_session
            if not stale_session(exc):
                raise exc
            reset_smb_sessions()        # volgende aanvraag bouwt een nieuwe verbinding op
            return _answer(503, STALE)

    try:
        import requests
    except ImportError:
        return

    @app.exception_handler(requests.ConnectionError)
    @app.exception_handler(requests.Timeout)
    async def download_unreachable(request: Request, exc):
        return _answer(502, DOWNLOAD)
