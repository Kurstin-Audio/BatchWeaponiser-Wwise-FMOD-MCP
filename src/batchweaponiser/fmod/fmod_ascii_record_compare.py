"""Complete ASCII byte comparison, not parsing or permission evidence."""


def _ascii_record_differs(raw,text):
    """Original full ASCII != comparison without another whole bytes buffer.

    This neither parses nor authorizes anything. The caller still retains its
    original decoded record and performs the original semantic comparison.
    Unknown types/non-ASCII preserve the original operator, hooks and errors.
    """
    if type(raw) is not bytes or type(text) is not str or not text.isascii():
        return raw!=text.encode('ascii')
    differs=len(raw)!=len(text)
    for offset in range(0,len(text),64*1024):
        block=text[offset:offset+64*1024].encode('ascii')
        if not differs and raw[offset:offset+len(block)]!=block:differs=True
    return differs
