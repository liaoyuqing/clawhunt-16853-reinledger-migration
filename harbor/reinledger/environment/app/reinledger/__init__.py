"""ReinLedger migration engine - candidate package. Implement per instruction.md."""


class ReinError(Exception):
    def __init__(self, code, detail=""):
        super().__init__(code)
        self.code = code
        self.detail = detail
