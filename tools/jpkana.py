import unicodedata
def jchar(c):
    if 0x20<=c<0x7F: return chr(c)
    if 0xA6<=c<=0xDF: return unicodedata.normalize('NFKC',chr(0xFF66+c-0xA6))
    if 0x86<=c<=0x9F:
        k=unicodedata.normalize('NFKC',chr(0xFF66+c+0x20-0xA6)); return chr(ord(k)-0x60) if 'ァ'<=k<='ヶ' else k
    if 0xE0<=c<=0xFD:
        k=unicodedata.normalize('NFKC',chr(0xFF66+c-0x20-0xA6)); return chr(ord(k)-0x60) if 'ァ'<=k<='ヶ' else k
    return None
