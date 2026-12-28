"""Why a file, a folder or a disk could not be used, in words of the user's language.

Windows and the libraries answer in English ("[WinError 3] The system cannot find the path
specified"); an answer that is not known here is shown as it came."""

from __future__ import annotations

import errno
from zipfile import BadZipFile

from ..backup import CopyDiffersError
from ..secure import FileFormatError
from .i18n import language, shown_path

_T = {
    "en": {
        "away": "the folder or file cannot be reached{at}. If it is on another disk or on the network, check that it is connected.",
        "refused": "Windows refused it{at}. The file may be open in another program, or you may not have permission for this folder.",
        "full": "the disk is full{at}",
        "protected": "the disk is write-protected{at}",
        "not_excel": "the file is damaged, or it is not an Excel file",
        "not_rrm": "the file is damaged, or it is not a RadRiskMap database",
        "differs": "the copy was not the same as the database, so it was deleted",
    },
    "ar": {
        "away": "تعذّر الوصول إلى المجلد أو الملف{at}. إن كان على قرص آخر أو على الشبكة، فتأكد من أنه موصول.",
        "refused": "رفض ويندوز ذلك{at}. ربما كان الملف مفتوحاً في برنامج آخر، أو ليس لك إذن باستخدام هذا المجلد.",
        "full": "القرص ممتلئ{at}",
        "protected": "القرص محمي من الكتابة{at}",
        "not_excel": "الملف تالف، أو ليس ملف Excel",
        "not_rrm": "الملف تالف، أو ليس قاعدة بيانات RadRiskMap",
        "differs": "النسخة لم تطابق قاعدة البيانات، فحُذفت",
    },
}
# by the number of Windows where the general one (errno) says less: not ready, unplugged, network gone ...
_WINDOWS = {19: "protected", 39: "full", 112: "full",
            **dict.fromkeys((21, 53, 55, 64, 67, 121, 433, 1167, 1222, 1231, 1232), "away")}
_ERRNO = {errno.ENOENT: "away", errno.EACCES: "refused", errno.EPERM: "refused", errno.ENOSPC: "full",
          errno.EROFS: "protected"}


def reason(e: Exception) -> str:
    """The error in words, with the file or folder that it is about."""
    path = None
    if isinstance(e, CopyDiffersError):
        key = "differs"
    elif isinstance(e, OSError):
        key = _WINDOWS.get(getattr(e, "winerror", None)) or _ERRNO.get(e.errno)
        path = e.filename2 or e.filename
    elif isinstance(e, FileFormatError):
        key = "not_rrm"
    else:  # a workbook is a zip file with certain parts in it
        key = "not_excel" if isinstance(e, (BadZipFile, KeyError)) else None
    if key is None:
        return str(e)
    return _T.get(language(), _T["en"])[key].format(at=f" ({shown_path(path)})" if path else "")
