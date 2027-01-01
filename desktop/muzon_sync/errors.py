class SyncError(Exception):
    """A problem the person can act on. [code] picks the words in the interface (web/i18n.js)."""

    def __init__(self, code, detail=""):
        super().__init__("%s %s" % (code, detail))
        self.code, self.detail = code, str(detail).strip()
